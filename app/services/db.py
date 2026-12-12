"""Database engine for local SQLite and Supabase PostgreSQL.

Raw SQL remains intentionally small and portable. SQLAlchemy manages engines,
connection pooling and transactions; this adapter preserves the starter's
sqlite-style qmark placeholders while using psycopg 3 for PostgreSQL.
"""
from __future__ import annotations

import json
import re
import sqlite3
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterable, Sequence

database_auth_context: ContextVar[dict | None] = ContextVar("database_auth_context", default=None)
database_org_context: ContextVar[str | None] = ContextVar("database_org_context", default=None)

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
        # Convert qmark placeholders without changing question marks inside SQL
        # string literals, quoted identifiers, comments, or dollar-quoted bodies.
        output: list[str] = []
        index = 0
        state = "normal"
        dollar_tag = ""
        block_depth = 0
        escape_string = False
        while index < len(statement):
            char = statement[index]
            next_two = statement[index:index + 2]

            if state == "normal":
                if next_two == "--":
                    output.append(next_two)
                    index += 2
                    state = "line_comment"
                    continue
                if next_two == "/*":
                    output.append(next_two)
                    index += 2
                    state = "block_comment"
                    block_depth = 1
                    continue
                if char == "'":
                    output.append(char)
                    previous_is_e = index > 0 and statement[index - 1] in "eE"
                    e_has_word_boundary = index < 2 or not (statement[index - 2].isalnum() or statement[index - 2] == "_")
                    escape_string = previous_is_e and e_has_word_boundary
                    index += 1
                    state = "single_quote"
                    continue
                if char == '"':
                    output.append(char)
                    index += 1
                    state = "double_quote"
                    continue
                if char == "$":
                    match = re.match(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$", statement[index:])
                    if match:
                        dollar_tag = match.group(0)
                        output.append(dollar_tag)
                        index += len(dollar_tag)
                        state = "dollar_quote"
                        continue
                if char == "?":
                    output.append("%s")
                else:
                    output.append(char)
                index += 1
                continue

            if state == "single_quote":
                output.append(char)
                index += 1
                if char == "'":
                    if index < len(statement) and statement[index] == "'":
                        output.append(statement[index])
                        index += 1
                    else:
                        state = "normal"
                elif char == "\\" and escape_string and index < len(statement):
                    # Backslash escapes are active in PostgreSQL E'...'-strings.
                    output.append(statement[index])
                    index += 1
                continue

            if state == "double_quote":
                output.append(char)
                index += 1
                if char == '"':
                    if index < len(statement) and statement[index] == '"':
                        output.append(statement[index])
                        index += 1
                    else:
                        state = "normal"
                continue

            if state == "line_comment":
                output.append(char)
                index += 1
                if char == "\n":
                    state = "normal"
                continue

            if state == "block_comment":
                if next_two == "/*":
                    output.append(next_two)
                    index += 2
                    block_depth += 1
                elif next_two == "*/":
                    output.append(next_two)
                    index += 2
                    block_depth -= 1
                    if block_depth == 0:
                        state = "normal"
                else:
                    output.append(char)
                    index += 1
                continue

            if state == "dollar_quote":
                if statement.startswith(dollar_tag, index):
                    output.append(dollar_tag)
                    index += len(dollar_tag)
                    state = "normal"
                else:
                    output.append(char)
                    index += 1
                continue

        return "".join(output)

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
                raw.exec_driver_sql("SET LOCAL ROLE authenticated")
                raw.exec_driver_sql("SELECT set_config('app.current_organization_id', %s, true)", (org_id,))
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
