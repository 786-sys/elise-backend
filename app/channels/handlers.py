from app.config import get_settings
from app.schemas import InboundMessage
from app.services.store import ConversationStore
from app.agents.workflow import EliseWorkflow
from app.services.crm import CRMService
from app.integrations.providers import (
    TwilioProvider,
    BrevoProvider,
    RedisSessionCache,
    GenericPropertyCRMAdapter,
)

class ChannelHandlers:
    """Channel-specific ingress/egress adapters around one shared Elise graph."""
    def __init__(self, store: ConversationStore, workflow: EliseWorkflow, crm: CRMService):
        self.store = store
        self.workflow = workflow
        self.crm = crm
        self.settings = get_settings()
        self.twilio = TwilioProvider()
        self.email = BrevoProvider()
        self.cache = RedisSessionCache()
        self.external_crm = GenericPropertyCRMAdapter()

    async def handle(self, channel: str, payload: InboundMessage) -> dict:
        customer_id = self.store.resolve_customer(
            sender=payload.sender,
            channel=channel,
            customer_id=payload.customer_id,
            display_name=payload.display_name,
        )
        conversation_id = self.store.get_or_create_conversation(customer_id, payload.conversation_id)
        await self.cache.set_last_conversation(customer_id, conversation_id)

        inbound_id, inserted = self.store.add_message_once(
            conversation_id=conversation_id,
            channel=channel,
            direction="inbound",
            body=payload.text,
            subject=payload.subject,
            external_message_id=payload.external_message_id,
        )
        if not inserted:
            previous = self.store.find_message_by_external_id(payload.external_message_id or "")
            previous_conversation = (previous or {}).get("conversation_id", conversation_id)
            history = self.store.get_history(previous_conversation, limit=100)
            previous_reply = next((item for item in reversed(history) if item["direction"] == "outbound"), None)
            return {
                "customer_id": customer_id,
                "conversation_id": previous_conversation,
                "channel": channel,
                "intent": "duplicate_event",
                "response": previous_reply["body"] if previous_reply else "This message was already processed.",
                "action": {"status": "duplicate_ignored"},
                "knowledge_sources": [],
                "delivery": "duplicate_ignored",
            }
        self.crm.record_interaction(customer_id, channel, "inbound", payload.text, payload.subject, sender=payload.sender)
        history = self.store.get_history(conversation_id)
        result = await self.workflow.ainvoke({
            "customer_id": customer_id,
            "conversation_id": conversation_id,
            "channel": channel,
            "message": payload.text,
            "history": history,
            "selected_property_id": payload.property_id,
        })
        self.store.add_message(conversation_id=conversation_id, channel=channel, direction="outbound", body=result["response"])
        self.crm.record_interaction(customer_id, channel, "outbound", result["response"])
        if result.get("action_result", {}).get("status") == "confirmed":
            self.crm.sync_ai_appointment(result["action_result"], customer_id)

        try:
            external_crm_sync = await self.external_crm.push_event("conversation.interaction", {
                "customer_id": customer_id,
                "conversation_id": conversation_id,
                "channel": channel,
                "message": payload.text,
                "response": result["response"],
                "intent": result.get("intent", "general"),
                "action": result.get("action_result", {}),
            })
        except Exception as exc:
            external_crm_sync = {"status": "failed", "reason": str(exc)}

        delivery = "not_sent_local_demo"
        if self.settings.auto_send_messages:
            try:
                if channel == "sms":
                    sent = await self.twilio.send_sms(payload.sender, result["response"])
                    delivery = {"status": "sent", "provider": "twilio", "provider_id": sent.get("sid")}
                elif channel == "email":
                    sent = await self.email.send_email(payload.sender, f"Re: {payload.subject or 'Property enquiry'}", result["response"])
                    delivery = {
                        "status": "sent",
                        "provider": "brevo",
                        **sent,
                    }
                else:
                    voice = result.get("voice_output", {})
                    delivery = {"status": voice.get("status", "voice_response_ready"), "audio_id": voice.get("audio_id")}
            except Exception as exc:
                delivery = {"status": "failed", "reason": str(exc)}

        return {
            "customer_id": customer_id,
            "conversation_id": conversation_id,
            "channel": channel,
            "intent": result.get("intent", "general"),
            "response": result["response"],
            "action": result.get("action_result", {}),
            "knowledge_sources": list(dict.fromkeys(item["source"] for item in result.get("knowledge", []))),
            "delivery": delivery,
            "voice_output": result.get("voice_output", {}),
            "external_crm_sync": external_crm_sync,
        }
