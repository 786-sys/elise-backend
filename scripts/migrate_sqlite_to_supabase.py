"""Idempotent SQLite -> Supabase PostgreSQL migration.

Dry-run is the default. Pass --apply to create the destination schema and copy rows.
The SQLite source is backed up before any destination writes.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, text

from app.config import get_settings

TABLE_ORDER = [
    "customers", "contact_points", "conversations", "messages", "appointments",
    "crm_properties", "crm_units", "crm_leads", "crm_customer_preferences",
    "crm_activities", "crm_tasks", "crm_appointments", "knowledge_chunks",
]


def vector_literal_from_json(value: str | None) -> str | None:
    """Return a pgvector literal for a valid 384-dimension local JSON embedding."""
    if not value:
        return None
    try:
        vector = json.loads(value)
        if not isinstance(vector, list) or len(vector) != 384:
            return None
        return "[" + ",".join(f"{float(item):.8f}" for item in vector) + "]"
    except (TypeError, ValueError, json.JSONDecodeError):
        return None


def normalize_url(url: str) -> str:
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def main() -> int:
    settings = get_settings()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", default=str(settings.database_file), help="Source SQLite database path")
    parser.add_argument("--apply", action="store_true", help="Actually create schema and copy rows; default is a dry run")
    parser.add_argument("--skip-schema", action="store_true", help="Skip executing sql/supabase_schema.sql (schema must already exist)")
    args = parser.parse_args()
    source_path = Path(args.source)
    if not source_path.is_file():
        parser.error(f"SQLite source does not exist: {source_path}")
    if not settings.database_url:
        parser.error("DATABASE_URL is empty. Configure the Supabase Session Pooler URI in .env first.")

    source = sqlite3.connect(str(source_path))
    source.row_factory = sqlite3.Row
    counts = {}
    for table in TABLE_ORDER:
        exists = source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone()
        if exists:
            counts[table] = source.execute(f'SELECT COUNT(*) AS n FROM "{table}"').fetchone()["n"]
    print("SQLite source:", source_path.resolve())
    print("Rows to migrate:")
    for table, count in counts.items():
        print(f"  {table}: {count}")
    print("Mode:", "APPLY" if args.apply else "DRY RUN (no destination writes)")
    if not args.apply:
        source.close()
        return 0

    backup_dir = source_path.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup_path = backup_dir / f"{source_path.stem}_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}.backup.db"
    backup = sqlite3.connect(str(backup_path))
    source.backup(backup)
    backup.close()
    print("Source backup:", backup_path.resolve())

    destination = create_engine(normalize_url(settings.database_url), pool_pre_ping=True)
    try:
        with destination.begin() as target:
            if not args.skip_schema:
                schema_path = Path(__file__).resolve().parents[1] / "sql" / "supabase_schema.sql"
                sql_text = schema_path.read_text(encoding="utf-8")
                for statement in (part.strip() for part in sql_text.split(";") if part.strip()):
                    target.exec_driver_sql(statement)
            for table in TABLE_ORDER:
                if table not in counts:
                    continue
                rows = source.execute(f'SELECT * FROM "{table}"').fetchall()
                if not rows:
                    continue
                columns = [row['name'] for row in source.execute(f'PRAGMA table_info("{table}")').fetchall()]
                # Older local databases predate resource-aware appointment booking.
                if table == "appointments" and "resource_key" not in columns:
                    columns.append("resource_key")
                    rows = [dict(row) | {"resource_key": "general"} for row in rows]
                if table == "knowledge_chunks":
                    # Local SQLite stores embeddings as JSON; Supabase stores the same
                    # 384 floats in pgvector. Text/source metadata is retained even when
                    # a row has no embedding so lexical retrieval remains available.
                    insert = text('''INSERT INTO public.knowledge_chunks
                        (id, source, chunk_index, text, embedding, created_at)
                        VALUES (:id, :source, :chunk_index, :text, CAST(:embedding AS vector), :created_at)
                        ON CONFLICT DO NOTHING''')
                    batch = []
                    for row in rows:
                        values = dict(row)
                        vector_literal = vector_literal_from_json(values.get("embedding_json"))
                        batch.append({
                            "id": values.get("id"),
                            "source": values.get("source"),
                            "chunk_index": values.get("chunk_index"),
                            "text": values.get("text"),
                            "embedding": vector_literal,
                            "created_at": values.get("created_at"),
                        })
                else:
                    quoted_columns = ", ".join(f'"{name}"' for name in columns)
                    bind_names = [f"v{i}" for i in range(len(columns))]
                    bind_sql = ", ".join(f":{name}" for name in bind_names)
                    insert = text(f'INSERT INTO public."{table}" ({quoted_columns}) VALUES ({bind_sql}) ON CONFLICT DO NOTHING')
                    batch = []
                    for row in rows:
                        values = dict(row)
                        batch.append({bind_names[i]: values.get(column) for i, column in enumerate(columns)})
                for offset in range(0, len(batch), 500):
                    target.execute(insert, batch[offset:offset + 500])
        with destination.connect() as target:
            for table, expected in counts.items():
                actual = target.execute(text(f'SELECT COUNT(*) FROM public."{table}"')).scalar_one()
                if actual < expected:
                    raise RuntimeError(f"Validation failed for {table}: target has {actual}, source has {expected}")
                print(f"Validated {table}: target={actual}, source={expected}")
    finally:
        destination.dispose()
        source.close()
    print("Migration completed. Re-run is safe because inserts use ON CONFLICT DO NOTHING.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
