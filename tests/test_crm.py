from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.services.store import ConversationStore
from app.services.crm import CRMService


class TestCRM(unittest.TestCase):
    def test_demo_crm_seed_has_realistic_inventory_and_leads(self):
        with TemporaryDirectory() as temp:
            db_path = Path(temp) / "crm-test.db"
            store = ConversationStore(db_path)
            crm = CRMService(db_path, seed_demo_data=True, database_engine=store.database_engine)
            self.assertEqual(len(crm.list_leads()), 10)
            self.assertEqual(len(crm.list_properties()), 4)
            self.assertEqual(sum(len(p["units"]) for p in crm.list_properties()), 9)
            self.assertEqual(len(crm.list_appointments()), 3)
            self.assertEqual(len(crm.list_tasks()), 5)
            self.assertEqual(crm.dashboard()["kpis"]["available_units"], 5)
            store.database_engine.dispose()

    def test_inbound_interaction_creates_crm_lead_for_new_customer(self):
        with TemporaryDirectory() as temp:
            db_path = Path(temp) / "crm-test.db"
            store = ConversationStore(db_path)
            crm = CRMService(db_path, seed_demo_data=False, database_engine=store.database_engine)
            customer_id = store.resolve_customer("+919999000123", "sms", display_name="Test Prospect")
            crm.record_interaction(customer_id, "sms", "inbound", "Looking for a 2BHK in Powai")
            lead = crm.get_lead(customer_id)
            self.assertIsNotNone(lead)
            self.assertEqual(lead["full_name"], "Test Prospect")
            self.assertEqual(len(lead["activities"]), 1)
            store.database_engine.dispose()

    def test_contact_update_keeps_channel_identity_index_synced(self):
        with TemporaryDirectory() as temp:
            db_path = Path(temp) / "crm-test.db"
            store = ConversationStore(db_path)
            crm = CRMService(db_path, seed_demo_data=True, database_engine=store.database_engine)
            lead = crm.list_leads()[0]
            old_phone = lead["phone"]
            new_phone = "+919999000456"
            crm.update_lead(lead["customer_id"], {"phone": new_phone})
            with store.connect() as conn:
                old = conn.execute("SELECT 1 FROM contact_points WHERE value_normalized=?", (old_phone,)).fetchone()
                new = conn.execute("SELECT customer_id FROM contact_points WHERE value_normalized=?", (new_phone,)).fetchone()
            self.assertIsNone(old)
            self.assertEqual(new["customer_id"], lead["customer_id"])
            store.database_engine.dispose()

    def test_ai_appointment_sync_is_idempotent(self):
        with TemporaryDirectory() as temp:
            db_path = Path(temp) / "crm-test.db"
            store = ConversationStore(db_path)
            crm = CRMService(db_path, seed_demo_data=True, database_engine=store.database_engine)
            lead = crm.list_leads()[0]
            booking = {"status": "confirmed", "appointment_id": "booking-test-1", "starts_at": "2026-12-20T14:00"}
            crm.sync_ai_appointment(booking, lead["customer_id"])
            crm.sync_ai_appointment(booking, lead["customer_id"])
            matches = [a for a in crm.list_appointments() if a["booking_id"] == "booking-test-1"]
            self.assertEqual(len(matches), 1)
            store.database_engine.dispose()


    def test_customer_preferences_persist_and_merge(self):
        with TemporaryDirectory() as temp:
            db_path = Path(temp) / "crm-preferences.db"
            store = ConversationStore(db_path)
            crm = CRMService(db_path, seed_demo_data=False, database_engine=store.database_engine)
            customer_id = store.resolve_customer(
                "+919999000789", "sms", display_name="Preference Prospect"
            )
            crm.record_interaction(
                customer_id, "sms", "inbound", "Looking for a 2BHK in Powai"
            )

            first = crm.update_customer_preferences(
                customer_id,
                {
                    "preferred_bedrooms": 2,
                    "preferred_locality": "Powai",
                    "budget_amount": 15_000_000,
                    "budget_currency": "INR",
                    "budget_type": "purchase",
                },
            )
            self.assertEqual(first["preferred_bedrooms"], 2)
            self.assertEqual(first["preferred_locality"], "Powai")
            self.assertEqual(first["budget_amount"], 15_000_000)

            # A later partial update must retain earlier preferences.
            second = crm.update_customer_preferences(
                customer_id, {"furnishing_preference": "semi-furnished"}
            )
            self.assertEqual(second["preferred_bedrooms"], 2)
            self.assertEqual(second["preferred_locality"], "Powai")
            self.assertEqual(second["budget_amount"], 15_000_000)
            self.assertEqual(second["furnishing_preference"], "semi-furnished")

            lead = crm.get_lead(customer_id)
            self.assertEqual(lead["preferred_bedrooms"], 2)
            self.assertEqual(lead["preferred_locality"], "Powai")
            store.database_engine.dispose()


    def test_create_lead_is_idempotent_for_existing_customer(self):
        with TemporaryDirectory() as temp:
            db_path = Path(temp) / "crm-idempotent.db"
            store = ConversationStore(db_path)
            crm = CRMService(db_path, seed_demo_data=False, database_engine=store.database_engine)
            customer_id = store.resolve_customer(
                "lead.once@example.com", "email", display_name="Lead Once"
            )
            lead_data = {
                "full_name": "Lead Once",
                "email": "lead.once@example.com",
                "preferred_bedrooms": 2,
                "preferred_locality": "Powai",
            }

            first = crm.create_lead(customer_id, lead_data)
            second = crm.create_lead(customer_id, lead_data)

            self.assertEqual(first["customer_id"], second["customer_id"])
            self.assertEqual(len(crm.list_leads()), 1)
            store.database_engine.dispose()


if __name__ == "__main__":
    unittest.main()
