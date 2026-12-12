from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from app.services.db import DatabaseEngine, ManagedConnection


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class ConversationStore:
    """Persistent cross-channel identity, messages and appointment store."""

    def __init__(self, database_path: Path | str | None = None, database_engine: DatabaseEngine | None = None):
        self.database_engine = database_engine or DatabaseEngine(database_path=database_path)
        self.database_path = str(database_path or "")
        self.initialize()

    def connect(self) -> ManagedConnection:
        return self.database_engine.connect()

    def initialize(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS customers (
                    id TEXT PRIMARY KEY,
                    display_name TEXT,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS contact_points (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                    contact_type TEXT NOT NULL CHECK(contact_type IN ('phone','email')),
                    value_normalized TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                    status TEXT NOT NULL DEFAULT 'open',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_customer_updated
                    ON conversations(customer_id, updated_at DESC);
                CREATE TABLE IF NOT EXISTS messages (
                    id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
                    channel TEXT NOT NULL CHECK(channel IN ('voice','sms','email')),
                    direction TEXT NOT NULL CHECK(direction IN ('inbound','outbound')),
                    body TEXT NOT NULL,
                    subject TEXT,
                    external_message_id TEXT,
                    delivery_status TEXT NOT NULL DEFAULT 'not_applicable',
                    provider_message_id TEXT,
                    delivery_error TEXT,
                    delivery_attempts INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
                    ON messages(conversation_id, created_at);
                CREATE UNIQUE INDEX IF NOT EXISTS idx_messages_external_id
                    ON messages(external_message_id) WHERE external_message_id IS NOT NULL;
                CREATE TABLE IF NOT EXISTS appointments (
                    id TEXT PRIMARY KEY,
                    customer_id TEXT NOT NULL REFERENCES customers(id),
                    conversation_id TEXT NOT NULL REFERENCES conversations(id),
                    starts_at TEXT NOT NULL,
                    purpose TEXT NOT NULL DEFAULT 'property_visit',
                    status TEXT NOT NULL DEFAULT 'confirmed',
                    resource_key TEXT NOT NULL DEFAULT 'general',
                    created_at TEXT NOT NULL
                );
                """
            )
            # Add delivery tracking to existing local databases without discarding messages.
            if self.database_engine.dialect == "sqlite":
                message_columns = {row["name"] for row in conn.execute("PRAGMA table_info(messages)").fetchall()}
                if "delivery_status" not in message_columns:
                    conn.execute("ALTER TABLE messages ADD COLUMN delivery_status TEXT NOT NULL DEFAULT 'not_applicable'")
                if "provider_message_id" not in message_columns:
                    conn.execute("ALTER TABLE messages ADD COLUMN provider_message_id TEXT")
                if "delivery_error" not in message_columns:
                    conn.execute("ALTER TABLE messages ADD COLUMN delivery_error TEXT")
                if "delivery_attempts" not in message_columns:
                    conn.execute("ALTER TABLE messages ADD COLUMN delivery_attempts INTEGER NOT NULL DEFAULT 0")
            # Forward-compatible upgrade for databases created by the earlier starter.
            if self.database_engine.dialect == "sqlite":
                columns = {row["name"] for row in conn.execute("PRAGMA table_info(appointments)").fetchall()}
                if "resource_key" not in columns:
                    conn.execute("ALTER TABLE appointments ADD COLUMN resource_key TEXT NOT NULL DEFAULT 'general'")
                table_row = conn.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='appointments'").fetchone()
                table_sql = (table_row or {}).get("sql", "") or ""
                normalized_sql = " ".join(table_sql.lower().split())
                # Remove the starter's overly broad UNIQUE(starts_at,status) constraint;
                # the partial index below only blocks active bookings for the same resource.
                if "unique(starts_at, status)" in normalized_sql or "unique (starts_at, status)" in normalized_sql:
                    conn.execute("ALTER TABLE appointments RENAME TO appointments_legacy")
                    conn.execute("""CREATE TABLE appointments (
                        id TEXT PRIMARY KEY,
                        customer_id TEXT NOT NULL REFERENCES customers(id),
                        conversation_id TEXT NOT NULL REFERENCES conversations(id),
                        starts_at TEXT NOT NULL,
                        purpose TEXT NOT NULL DEFAULT 'property_visit',
                        status TEXT NOT NULL DEFAULT 'confirmed',
                        resource_key TEXT NOT NULL DEFAULT 'general',
                        created_at TEXT NOT NULL
                    )""")
                    conn.execute("INSERT INTO appointments(id,customer_id,conversation_id,starts_at,purpose,status,resource_key,created_at) SELECT id,customer_id,conversation_id,starts_at,purpose,status,resource_key,created_at FROM appointments_legacy")
                    conn.execute("DROP TABLE appointments_legacy")
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_appointments_confirmed_resource_slot ON appointments(resource_key, starts_at) WHERE status='confirmed'")
            else:
                conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_appointments_confirmed_resource_slot ON appointments(resource_key, starts_at) WHERE status='confirmed'")

    @staticmethod
    def normalize_contact(contact_type: str, value: str) -> str:
        value = value.strip()
        if contact_type == "email":
            return value.lower()
        digits = "".join(ch for ch in value if ch.isdigit())
        return f"+{digits}" if value.startswith("+") else digits

    def resolve_customer(self, sender: str, channel: str, customer_id: str | None = None, display_name: str | None = None) -> str:
        contact_type = "email" if channel == "email" else "phone"
        normalized = self.normalize_contact(contact_type, sender)
        if not normalized:
            raise ValueError("Sender must contain a valid phone number or email address")
        with self.connect() as conn:
            if customer_id:
                row = conn.execute("SELECT id FROM customers WHERE id = ?", (customer_id,)).fetchone()
                if not row:
                    conn.execute("INSERT INTO customers(id, display_name, created_at) VALUES(?,?,?)", (customer_id, display_name, utc_now()))
                existing = conn.execute("SELECT customer_id FROM contact_points WHERE value_normalized = ?", (normalized,)).fetchone()
                if existing and existing["customer_id"] != customer_id:
                    raise ValueError("This contact is already linked to a different customer")
                conn.execute(
                    "INSERT OR IGNORE INTO contact_points(id, customer_id, contact_type, value_normalized, created_at) VALUES(?,?,?,?,?)",
                    (str(uuid.uuid4()), customer_id, contact_type, normalized, utc_now()),
                )
                return customer_id

            row = conn.execute("SELECT customer_id FROM contact_points WHERE value_normalized = ?", (normalized,)).fetchone()
            if row:
                if display_name:
                    conn.execute("UPDATE customers SET display_name = COALESCE(display_name, ?) WHERE id = ?", (display_name, row["customer_id"]))
                return row["customer_id"]
            new_id, now = str(uuid.uuid4()), utc_now()
            conn.execute("INSERT INTO customers(id, display_name, created_at) VALUES(?,?,?)", (new_id, display_name, now))
            conn.execute("INSERT INTO contact_points(id, customer_id, contact_type, value_normalized, created_at) VALUES(?,?,?,?,?)", (str(uuid.uuid4()), new_id, contact_type, normalized, now))
            return new_id

    def link_contact(self, customer_id: str, contact_type: str, value: str) -> None:
        normalized = self.normalize_contact(contact_type, value)
        if not normalized:
            raise ValueError("Contact value is empty")
        with self.connect() as conn:
            customer = conn.execute("SELECT id FROM customers WHERE id = ?", (customer_id,)).fetchone()
            if not customer:
                raise ValueError("Customer not found")
            existing = conn.execute("SELECT customer_id FROM contact_points WHERE value_normalized = ?", (normalized,)).fetchone()
            if existing and existing["customer_id"] != customer_id:
                raise ValueError("That contact point is already assigned to another customer")
            conn.execute("INSERT OR IGNORE INTO contact_points(id, customer_id, contact_type, value_normalized, created_at) VALUES(?,?,?,?,?)", (str(uuid.uuid4()), customer_id, contact_type, normalized, utc_now()))

    def get_or_create_conversation(self, customer_id: str, conversation_id: str | None = None) -> str:
        with self.connect() as conn:
            if conversation_id:
                row = conn.execute("SELECT id FROM conversations WHERE id = ? AND customer_id = ?", (conversation_id, customer_id)).fetchone()
                if not row:
                    raise ValueError("Conversation not found for this customer")
                return conversation_id
            row = conn.execute("SELECT id FROM conversations WHERE customer_id = ? AND status = 'open' ORDER BY updated_at DESC LIMIT 1", (customer_id,)).fetchone()
            if row:
                return row["id"]
            new_id, now = str(uuid.uuid4()), utc_now()
            conn.execute("INSERT INTO conversations(id, customer_id, status, created_at, updated_at) VALUES(?,?,'open',?,?)", (new_id, customer_id, now, now))
            return new_id

    def add_message(
        self,
        conversation_id: str,
        channel: str,
        direction: str,
        body: str,
        subject: str | None = None,
        external_message_id: str | None = None,
        delivery_status: str = "not_applicable",
    ) -> str:
        message_id, now = str(uuid.uuid4()), utc_now()
        with self.connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO messages(id, conversation_id, channel, direction, body, subject, external_message_id, delivery_status, created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                (message_id, conversation_id, channel, direction, body, subject, external_message_id, delivery_status, now),
            )
            if external_message_id:
                existing = conn.execute("SELECT id FROM messages WHERE external_message_id = ?", (external_message_id,)).fetchone()
                if existing:
                    message_id = existing["id"]
            conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
        return message_id


    def get_last_outbound_message(self, conversation_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            return conn.execute(
                "SELECT id, body, delivery_status, provider_message_id, delivery_error, delivery_attempts "
                "FROM messages WHERE conversation_id = ? AND direction = 'outbound' "
                "ORDER BY created_at DESC LIMIT 1",
                (conversation_id,),
            ).fetchone()

    def update_message_delivery(
        self,
        message_id: str,
        status: str,
        provider_message_id: str | None = None,
        error: str | None = None,
    ) -> None:
        allowed = {"pending", "sent", "failed", "disabled", "ready"}
        if status not in allowed:
            raise ValueError("Unsupported delivery status")
        with self.connect() as conn:
            conn.execute(
                "UPDATE messages SET delivery_status = ?, provider_message_id = COALESCE(?, provider_message_id), "
                "delivery_error = ?, delivery_attempts = delivery_attempts + 1 WHERE id = ? AND direction = 'outbound'",
                (status, provider_message_id, error, message_id),
            )

    def add_message_once(
        self,
        conversation_id: str,
        channel: str,
        direction: str,
        body: str,
        subject: str | None = None,
        external_message_id: str | None = None,
    ) -> tuple[str, bool]:
        """Atomically insert an event and report whether this caller won the dedupe race."""
        if not external_message_id:
            return self.add_message(conversation_id, channel, direction, body, subject), True
        message_id, now = str(uuid.uuid4()), utc_now()
        with self.connect() as conn:
            result = conn.execute(
                "INSERT OR IGNORE INTO messages(id, conversation_id, channel, direction, body, subject, external_message_id, created_at) VALUES(?,?,?,?,?,?,?,?)",
                (message_id, conversation_id, channel, direction, body, subject, external_message_id, now),
            )
            inserted = result.rowcount > 0
            row = conn.execute(
                "SELECT id FROM messages WHERE external_message_id = ?",
                (external_message_id,),
            ).fetchone()
            if row:
                message_id = row["id"]
            if inserted:
                conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
        return message_id, inserted

    def find_message_by_external_id(self, external_message_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT id, conversation_id, direction, body, created_at FROM messages WHERE external_message_id = ?", (external_message_id,)).fetchone()
        return row

    def get_history(self, conversation_id: str, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT channel, direction, body, subject, created_at FROM messages WHERE conversation_id = ? ORDER BY created_at DESC LIMIT ?", (conversation_id, max(1, min(limit, 250)))).fetchall()
        return list(reversed(rows))

    def book_appointment(self, customer_id: str, conversation_id: str, starts_at: str, purpose: str, resource_key: str = "general") -> dict[str, Any]:
        appointment_id, now = str(uuid.uuid4()), utc_now()
        try:
            with self.database_engine.transaction(immediate=True, resource_key=f"{resource_key}:{starts_at}") as conn:
                conflict = conn.execute("SELECT id FROM appointments WHERE resource_key = ? AND starts_at = ? AND status = 'confirmed'", (resource_key, starts_at)).fetchone()
                if conflict:
                    return {"status": "unavailable", "starts_at": starts_at}
                conn.execute(
                    "INSERT INTO appointments(id, customer_id, conversation_id, starts_at, purpose, status, resource_key, created_at) VALUES(?,?,?,?,?,'confirmed',?,?)",
                    (appointment_id, customer_id, conversation_id, starts_at, purpose, resource_key, now),
                )
            return {"status": "confirmed", "appointment_id": appointment_id, "starts_at": starts_at, "resource_key": resource_key}
        except Exception as exc:
            # Integrity errors from a concurrent request are reported as an occupied slot.
            if "unique" in str(exc).lower() or isinstance(exc, sqlite3.IntegrityError):
                return {"status": "unavailable", "starts_at": starts_at}
            raise
