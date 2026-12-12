from __future__ import annotations

import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.services.store import ConversationStore


def customer_and_conversation(store: ConversationStore, phone: str = "+919900000001"):
    customer_id = store.resolve_customer(phone, "sms", display_name="Regression Customer")
    conversation_id = store.get_or_create_conversation(customer_id)
    return customer_id, conversation_id


class TestDatabaseReliability(unittest.TestCase):
    def test_connection_is_closed_and_database_can_be_removed(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "cleanup.db"
            store = ConversationStore(path)
            customer_and_conversation(store)
            # Do not dispose the engine: NullPool must release the SQLite file
            # handle as soon as each ManagedConnection context exits (important on Windows).
            path.unlink()
            self.assertFalse(path.exists())
            store.database_engine.dispose()

    def test_inbound_message_external_id_is_idempotent(self):
        with TemporaryDirectory() as temp:
            store = ConversationStore(Path(temp) / "messages.db")
            _, conversation_id = customer_and_conversation(store)
            first = store.add_message_once(conversation_id, "sms", "inbound", "Hello", external_message_id="SM-test-1")
            second = store.add_message_once(conversation_id, "sms", "inbound", "Hello retried", external_message_id="SM-test-1")
            self.assertEqual(first, (first[0], True))
            self.assertEqual(second, (first[0], False))
            self.assertEqual(store.find_message_by_external_id("SM-test-1")["body"], "Hello")
            self.assertEqual(len(store.get_history(conversation_id)), 1)
            store.database_engine.dispose()

    def test_booking_conflict_is_scoped_to_resource_and_active_status(self):
        with TemporaryDirectory() as temp:
            store = ConversationStore(Path(temp) / "booking.db")
            customer_id, conversation_id = customer_and_conversation(store)
            slot = "2026-12-15T14:00"
            first = store.book_appointment(customer_id, conversation_id, slot, "property_visit", "property:A")
            blocked = store.book_appointment(customer_id, conversation_id, slot, "property_visit", "property:A")
            other_resource = store.book_appointment(customer_id, conversation_id, slot, "property_visit", "property:B")
            self.assertEqual(first["status"], "confirmed")
            self.assertEqual(blocked["status"], "unavailable")
            self.assertEqual(other_resource["status"], "confirmed")
            with store.connect() as conn:
                conn.execute("UPDATE appointments SET status='cancelled' WHERE id=?", (first["appointment_id"],))
            after_cancel = store.book_appointment(customer_id, conversation_id, slot, "property_visit", "property:A")
            self.assertEqual(after_cancel["status"], "confirmed")
            store.database_engine.dispose()

    def test_legacy_global_appointment_unique_constraint_is_removed(self):
        with TemporaryDirectory() as temp:
            path = Path(temp) / "legacy.db"
            raw = sqlite3.connect(path)
            raw.executescript("""
                CREATE TABLE customers(id TEXT PRIMARY KEY, display_name TEXT, created_at TEXT NOT NULL);
                CREATE TABLE contact_points(id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, contact_type TEXT NOT NULL, value_normalized TEXT NOT NULL UNIQUE, created_at TEXT NOT NULL);
                CREATE TABLE conversations(id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
                CREATE TABLE messages(id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL, channel TEXT NOT NULL, direction TEXT NOT NULL, body TEXT NOT NULL, subject TEXT, external_message_id TEXT, created_at TEXT NOT NULL);
                CREATE TABLE appointments(
                  id TEXT PRIMARY KEY, customer_id TEXT NOT NULL, conversation_id TEXT NOT NULL,
                  starts_at TEXT NOT NULL, purpose TEXT NOT NULL DEFAULT 'property_visit',
                  status TEXT NOT NULL DEFAULT 'confirmed', created_at TEXT NOT NULL,
                  UNIQUE(starts_at, status)
                );
            """)
            raw.close()
            store = ConversationStore(path)
            customer_id, conversation_id = customer_and_conversation(store)
            slot = "2026-12-16T15:00"
            a = store.book_appointment(customer_id, conversation_id, slot, "tour", "unit:1")
            b = store.book_appointment(customer_id, conversation_id, slot, "tour", "unit:2")
            self.assertEqual(a["status"], "confirmed")
            self.assertEqual(b["status"], "confirmed")
            store.database_engine.dispose()

    def test_outbound_delivery_state_is_persisted_for_retry(self):
        with TemporaryDirectory() as temp:
            store = ConversationStore(Path(temp) / "delivery.db")
            _, conversation_id = customer_and_conversation(store)
            message_id = store.add_message(
                conversation_id,
                "sms",
                "outbound",
                "Your viewing is confirmed.",
                delivery_status="pending",
            )
            store.update_message_delivery(message_id, "failed", error="Provider unavailable")
            failed = store.get_last_outbound_message(conversation_id)
            self.assertEqual(failed["id"], message_id)
            self.assertEqual(failed["delivery_status"], "failed")
            self.assertEqual(failed["delivery_attempts"], 1)
            store.update_message_delivery(message_id, "sent", provider_message_id="SM-provider-id")
            sent = store.get_last_outbound_message(conversation_id)
            self.assertEqual(sent["delivery_status"], "sent")
            self.assertEqual(sent["provider_message_id"], "SM-provider-id")
            self.assertEqual(sent["delivery_attempts"], 2)
            store.database_engine.dispose()

    def test_database_backup_creates_consistent_copy(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            store = ConversationStore(root / "source.db")
            customer_id, _ = customer_and_conversation(store)
            backup_path = store.database_engine.backup_database(root / "backups" / "snapshot.db")
            self.assertTrue(backup_path.is_file())
            copied = sqlite3.connect(backup_path)
            try:
                count = copied.execute("SELECT COUNT(*) FROM customers WHERE id=?", (customer_id,)).fetchone()[0]
                self.assertEqual(count, 1)
            finally:
                copied.close()
            store.database_engine.dispose()

    def test_embedding_json_migration_requires_384_dimensions(self):
        import json
        from scripts.migrate_sqlite_to_supabase import vector_literal_from_json
        valid = vector_literal_from_json(json.dumps([0.25] * 384))
        invalid = vector_literal_from_json(json.dumps([0.25] * 3))
        self.assertTrue(valid.startswith("[0.25000000,"))
        self.assertTrue(valid.endswith("]"))
        self.assertIsNone(invalid)

    def test_postgres_url_is_normalized_for_psycopg(self):
        from scripts.migrate_sqlite_to_supabase import normalize_url
        raw = "postgresql://postgres:private-password@host.example:5432/postgres?sslmode=require"
        normalized = normalize_url(raw)
        self.assertTrue(normalized.startswith("postgresql+psycopg://"))
        self.assertIn("sslmode=require", normalized)


if __name__ == "__main__":
    unittest.main()


def test_postgres_qmark_translation_ignores_sql_literals_identifiers_and_comments():
    from app.services.db import ManagedConnection

    statement = "SELECT '?' AS question, \"?column\" FROM sample WHERE id = ? -- ?\nAND note = 'it''s ?' /* ? */ AND other = ?"
    translated = ManagedConnection._postgres_sql(statement)
    assert translated == "SELECT '?' AS question, \"?column\" FROM sample WHERE id = %s -- ?\nAND note = 'it''s ?' /* ? */ AND other = %s"


def test_postgres_qmark_translation_ignores_dollar_quoted_body():
    from app.services.db import ManagedConnection

    statement = "SELECT $$?$$, $body$?; ?$body$ FROM sample WHERE id = ?"
    translated = ManagedConnection._postgres_sql(statement)
    assert translated == "SELECT $$?$$, $body$?; ?$body$ FROM sample WHERE id = %s"


def test_postgres_qmark_translation_handles_escape_strings():
    from app.services.db import ManagedConnection

    statement = "SELECT E'escaped \\\'? value' AS text_value WHERE id = ?"
    translated = ManagedConnection._postgres_sql(statement)
    assert translated == "SELECT E'escaped \\\'? value' AS text_value WHERE id = %s"
