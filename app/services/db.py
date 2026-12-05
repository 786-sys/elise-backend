"""Database engine for local SQLite and Supabase PostgreSQL.

Raw SQL remains intentionally small and portable. SQLAlchemy manages engines,
connection pooling and transactions; this adapter preserves the starter's
sqlite-style qmark placeholders while using psycopg 3 for PostgreSQL.
"""
from __future__ import annotations

import re
from contextvars import ContextVar
import json

database_auth_context: ContextVar[dict | None] = ContextVar("database_auth_context", default=None)
database_org_context: ContextVar[str | None] = ContextVar("database_org_context", default=None)
database_public_ingress_context: ContextVar[bool] = ContextVar("database_public_ingress_context", default=False)
# Anonymous website enquiries use an opaque per-browser token; sender values must
# not be used to merge them into an existing verified customer identity.
database_unverified_public_context: ContextVar[bool] = ContextVar("database_unverified_public_context", default=False)
import shutil
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Sequence
from urllib.parse import urlsplit, urlunsplit

from sqlalchemy import create_engine, event
from sqlalchemy.engine import Engine
from sqlalchemy.pool import NullPool


class ResultAdapter:
    def __init__(self, result: Any):
        self._result = result
        self.rowcount = getattr(result, "rowcount", -1)

    def fetchone(self):
        row = self._result.mappings().first()
        return dict(row) if row is not None else None

    def fetchall(self):
        return [dict(row) for row in self._result.mappings().all()]

    def first(self):
        return self.fetchone()


class ManagedConnection:
    def __init__(self, connection, dialect: str):
        self.raw = connection
        self.dialect = dialect
        self._closed = False

    @staticmethod
    def _postgres_sql(sql: str) -> str:
        statement = sql.strip().rstrip(";")
        ignore_insert = bool(re.match(r"INSERT\s+OR\s+IGNORE\s+INTO", statement, re.I))
        if ignore_insert:
            statement = re.sub(r"INSERT\s+OR\s+IGNORE\s+INTO", "INSERT INTO", statement, count=1, flags=re.I)
            if not re.search(r"\bON\s+CONFLICT\b", statement, re.I):
                statement += " ON CONFLICT DO NOTHING"
        # The application's SQL does not contain question marks inside literals.
        return statement.replace("?", "%s")

    def execute(self, sql: str, params: Sequence[Any] | None = None) -> ResultAdapter:
        statement = sql.strip()
        if self.dialect == "postgresql":
            if statement.upper().startswith("PRAGMA"):
                return ResultAdapter(self.raw.exec_driver_sql("SELECT 1 WHERE FALSE"))
            statement = self._postgres_sql(statement)
        result = self.raw.exec_driver_sql(statement, tuple(params or ()))
        return ResultAdapter(result)

    def executemany(self, sql: str, rows: Iterable[Sequence[Any]]):
        statement = self._postgres_sql(sql) if self.dialect == "postgresql" else sql
        values = [tuple(row) for row in rows]
        if not values:
            return ResultAdapter(self.raw.exec_driver_sql("SELECT 1 WHERE FALSE"))
        return ResultAdapter(self.raw.exec_driver_sql(statement, values))

    def executescript(self, script: str) -> None:
        # All bundled DDL consists of ordinary CREATE/ALTER statements; no stored
        # procedures or semicolons inside string literals are used here.
        statements = [part.strip() for part in script.split(";") if part.strip()]
        for statement in statements:
            self.execute(statement)

    def close(self) -> None:
        if not self._closed:
            self.raw.close()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        try:
            if self.raw.in_transaction():
                if exc_type is None:
                    self.raw.commit()
                else:
                    self.raw.rollback()
        finally:
            self.close()
        return False


class DatabaseEngine:
    """One configured database backend shared by CRM and conversation services."""

    def __init__(self, database_url: str | None = None, database_path: str | Path | None = None):
        if database_url and database_url.strip():
            clean_url = database_url.strip()
            if clean_url.startswith("postgres://"):
                clean_url = "postgresql+psycopg://" + clean_url[len("postgres://"):]
            elif clean_url.startswith("postgresql://"):
                clean_url = "postgresql+psycopg://" + clean_url[len("postgresql://"):]
            self.database_url = clean_url
            self.dialect = "postgresql" if clean_url.startswith("postgresql") else "sqlite"
        else:
            path = Path(database_path or "data/elise_local.db")
            path.parent.mkdir(parents=True, exist_ok=True)
            self.database_url = f"sqlite:///{path.as_posix()}"
            self.dialect = "sqlite"
        self.engine: Engine = self._build_engine()

    def _build_engine(self) -> Engine:
        if self.dialect == "sqlite":
            engine = create_engine(
                self.database_url,
                connect_args={"check_same_thread": False, "timeout": 15},
                pool_pre_ping=True,
                poolclass=NullPool,  # Physically close SQLite handles on Windows after each context.
            )

            @event.listens_for(engine, "connect")
            def _configure_sqlite(dbapi_connection, _connection_record):
                cursor = dbapi_connection.cursor()
                cursor.execute("PRAGMA foreign_keys = ON")
                cursor.execute("PRAGMA busy_timeout = 15000")
                cursor.execute("PRAGMA journal_mode = WAL")
                cursor.close()
            return engine
        return create_engine(self.database_url, pool_pre_ping=True, pool_size=5, max_overflow=10)

    def connect(self) -> ManagedConnection:
        raw = self.engine.connect()
        context = database_auth_context.get()
        if self.dialect == "postgresql":
            org_id = database_org_context.get()
            if org_id:
                # Public portal/provider ingress runs as the restricted authenticated
                # role and is admitted only by tenant-scoped ingress RLS policies.
                raw.exec_driver_sql("SET LOCAL ROLE authenticated")
                raw.exec_driver_sql("SELECT set_config('app.current_organization_id', %s, true)", (org_id,))
                if database_public_ingress_context.get():
                    raw.exec_driver_sql("SELECT set_config('app.public_ingress', 'true', true)")
            if context:
                # Apply caller identity so PostgreSQL RLS evaluates auth.uid() on every query.
                raw.exec_driver_sql("SET LOCAL ROLE authenticated")
                claims = {"sub": context["sub"], "role": "authenticated", "aud": "authenticated"}
                raw.exec_driver_sql("SELECT set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
                raw.exec_driver_sql("SELECT set_config('request.jwt.claim.sub', %s, true)", (context["sub"],))
        return ManagedConnection(raw, self.dialect)

    @contextmanager
    def transaction(self, *, immediate: bool = False, resource_key: str = "appointments"):
        with self.connect() as conn:
            if immediate:
                if self.dialect == "sqlite":
                    conn.execute("BEGIN IMMEDIATE")
                else:
                    # Serialize bookings for the same resource/slot without locking
                    # unrelated property calendars.
                    conn.execute("SELECT pg_advisory_xact_lock(hashtext(?))", (resource_key,))
            yield conn

    @property
    def backend_name(self) -> str:
        return "supabase_postgresql" if self.dialect == "postgresql" else "sqlite"

    def backup_database(self, destination: str | Path) -> Path:
        if self.dialect != "sqlite":
            raise RuntimeError("Use a Supabase-managed backup for PostgreSQL databases")
        source_url = self.database_url.removeprefix("sqlite:///")
        source = Path(source_url)
        target = Path(destination)
        target.parent.mkdir(parents=True, exist_ok=True)
        source_conn = sqlite3.connect(str(source))
        target_conn = sqlite3.connect(str(target))
        try:
            source_conn.backup(target_conn)
        finally:
            target_conn.close()
            source_conn.close()
        return target

    def dispose(self) -> None:
        self.engine.dispose()
