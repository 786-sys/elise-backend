import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from app.services.store import ConversationStore
from app.services.knowledge_base import LocalKnowledgeBase
from app.services.crm import CRMService
from app.agents.workflow import EliseWorkflow
from app.agents.llm import ResponseModel
from app.agents.roles import IntentParserRAGAgent


class TestWorkflow(unittest.TestCase):
    def test_cross_channel_context_and_booking(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            db = ConversationStore(root / "test.db")
            kb_dir = root / "kb"
            kb_dir.mkdir()
            (kb_dir / "faq.md").write_text("Property visits can be booked after checking the calendar.", encoding="utf-8")
            kb = LocalKnowledgeBase(kb_dir, db.database_engine)
            crm = CRMService(root / "test.db", seed_demo_data=True, database_engine=db.database_engine)
            workflow = EliseWorkflow(db, kb, crm)

            customer_id = db.resolve_customer("+919999000000", "sms", display_name="Demo Customer")
            conversation_id = db.get_or_create_conversation(customer_id)
            db.add_message(conversation_id, "sms", "inbound", "I am looking for an apartment.")
            history = db.get_history(conversation_id)

            result = asyncio.run(workflow.ainvoke({
                "customer_id": customer_id,
                "conversation_id": conversation_id,
                "channel": "voice",
                "message": "Please schedule a visit in Powai for 2026-12-01 14:00",
                "history": history,
            }))
            self.assertEqual(result["intent"], "schedule_visit")
            self.assertEqual(result["action_result"]["status"], "confirmed")
            self.assertTrue(result["action_result"]["resource_key"].startswith("property:"))
            db.database_engine.dispose()

    def test_negated_booking_does_not_schedule_and_property_inventory_is_retrieved(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            store = ConversationStore(root / "inventory.db")
            kb_dir = root / "kb"
            kb_dir.mkdir()
            kb = LocalKnowledgeBase(kb_dir, store.database_engine)
            crm = CRMService(root / "inventory.db", seed_demo_data=True, database_engine=store.database_engine)
            customer_id = store.resolve_customer(
                "+919999000322", "sms", display_name="Inventory Test"
            )
            crm.record_interaction(
                customer_id, "sms", "inbound", "Checking a property listing"
            )
            agent = IntentParserRAGAgent(kb, crm)

            result = asyncio.run(agent.run({
                "customer_id": customer_id,
                "message": "What is the monthly rent for Harborline Heights in Powai? Do not book an appointment.",
                "history": [],
            }))

            self.assertEqual(result["intent"], "property_question")
            self.assertTrue(result["inventory_context"])
            harborline = next(
                item for item in result["inventory_context"]
                if item["property_name"] == "Harborline Heights"
            )
            self.assertTrue(any(
                unit["monthly_rent_inr"] == 48500
                for unit in harborline["units"]
            ))
            store.database_engine.dispose()

    def test_fallback_prefers_matching_inventory_over_generic_preferences(self):
        response = ResponseModel.fallback({
            "intent": "property_question",
            "customer_preferences": {"preferred_locality": "Powai", "preferred_bedrooms": 2},
            "inventory_context": [{
                "property_name": "Harborline Heights",
                "locality": "Powai",
                "units": [{
                    "bedrooms": 2,
                    "monthly_rent_inr": 48500,
                    "availability": "available",
                }],
            }],
        })
        self.assertIn("Harborline Heights", response)
        self.assertIn("48,500", response)
        self.assertIn("available", response)

    def test_system_prompt_includes_tenant_crm_inventory_evidence(self):
        prompt = ResponseModel.system_prompt({
            "channel": "sms",
            "intent": "property_question",
            "inventory_context": [{
                "property_name": "Harborline Heights",
                "locality": "Powai",
                "units": [{
                    "unit_code": "1204",
                    "bedrooms": 2,
                    "monthly_rent_inr": 48500,
                    "availability": "available",
                }],
            }],
        })
        self.assertIn("Harborline Heights", prompt)
        self.assertIn("48500", prompt)
        self.assertIn("latest CRM-listed status", prompt)

    def test_reschedule_intent_takes_priority_over_visit_keyword(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            db = ConversationStore(root / "intent.db")
            kb = LocalKnowledgeBase(root / "kb", db.database_engine)
            agent = IntentParserRAGAgent(kb)
            result = asyncio.run(agent.run({"message": "Please reschedule my property visit"}))
            self.assertEqual(result["intent"], "appointment_change")
            db.database_engine.dispose()


    def test_intent_agent_extracts_and_returns_customer_preferences(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            db = ConversationStore(root / "preferences.db")
            kb_dir = root / "kb"
            kb_dir.mkdir()
            kb = LocalKnowledgeBase(kb_dir, db.database_engine)
            crm = CRMService(root / "preferences.db", seed_demo_data=True, database_engine=db.database_engine)
            customer_id = db.resolve_customer(
                "+919999000321", "sms", display_name="Memory Test"
            )
            crm.record_interaction(
                customer_id, "sms", "inbound", "I am looking for an apartment"
            )
            agent = IntentParserRAGAgent(kb, crm)

            result = asyncio.run(agent.run({
                "customer_id": customer_id,
                "message": "Do you remember my requirements?",
                "history": [{
                    "channel": "email",
                    "direction": "inbound",
                    "body": "I need a 2BHK in Powai with a budget of 1.5 crore.",
                }],
            }))

            preferences = result["customer_preferences"]
            self.assertEqual(preferences["preferred_bedrooms"], 2)
            self.assertEqual(preferences["preferred_locality"], "Powai")
            self.assertEqual(preferences["budget_amount"], 15_000_000)
            self.assertEqual(preferences["budget_type"], "purchase")

            persisted = crm.get_customer_preferences(customer_id)
            self.assertEqual(persisted["preferred_bedrooms"], 2)
            self.assertEqual(persisted["preferred_locality"], "Powai")
            db.database_engine.dispose()


    def test_response_model_uses_saved_preferences_in_prompt_and_fallback(self):
        state = {
            "channel": "sms",
            "intent": "property_question",
            "customer_preferences": {
                "preferred_bedrooms": 2,
                "preferred_locality": "Powai",
                "budget_amount": 15_000_000,
                "budget_currency": "INR",
                "budget_type": "purchase",
            },
        }
        prompt = ResponseModel.system_prompt(state)
        self.assertIn('"preferred_bedrooms": 2', prompt)
        self.assertIn('"preferred_locality": "Powai"', prompt)
        self.assertIn("Never prefix replies with internal channel labels", prompt)

        fallback = ResponseModel.fallback(state)
        self.assertIn("2BHK", fallback)
        self.assertIn("Powai", fallback)
        self.assertIn("15,000,000", fallback)


if __name__ == "__main__":
    unittest.main()
