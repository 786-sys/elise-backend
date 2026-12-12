from __future__ import annotations

import logging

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
    ProviderConfigurationError,
)

logger = logging.getLogger("elise.channels")


class ChannelHandlers:
    """Channel-specific ingress/egress adapters around the shared Elise graph."""

    def __init__(self, store: ConversationStore, workflow: EliseWorkflow, crm: CRMService):
        self.store = store
        self.workflow = workflow
        self.crm = crm
        self.settings = get_settings()
        self.twilio = TwilioProvider()
        self.email = BrevoProvider()
        self.cache = RedisSessionCache()
        self.external_crm = GenericPropertyCRMAdapter()

    async def _deliver(self, channel: str, recipient: str, subject: str | None, body: str, voice_output: dict | None = None) -> dict | str:
        if not self.settings.auto_send_messages:
            return "not_sent_local_demo"
        try:
            if channel == "sms":
                sent = await self.twilio.send_sms(recipient, body)
                return {"status": "sent", "provider": "twilio", "provider_id": sent.get("sid")}
            if channel == "email":
                sent = await self.email.send_email(recipient, f"Re: {subject or 'Property enquiry'}", body)
                return {"status": "sent", "provider": "brevo", **sent}
            voice_output = voice_output or {}
            return {
                "status": voice_output.get("status", "voice_response_ready"),
                "audio_id": voice_output.get("audio_id"),
            }
        except (ProviderConfigurationError, ValueError):
            logger.exception("Outbound %s delivery could not be configured or validated", channel)
            return {"status": "failed", "reason": f"{channel.upper()} delivery is not configured correctly."}
        except Exception:
            logger.exception("Outbound %s provider request failed", channel)
            return {"status": "failed", "reason": f"{channel.upper()} delivery failed. Check server logs and provider status."}

    async def handle(self, channel: str, payload: InboundMessage) -> dict:
        customer_id = self.store.resolve_customer(
            sender=payload.sender,
            channel=channel,
            customer_id=payload.customer_id,
            display_name=payload.display_name,
        )
        conversation_id = self.store.get_or_create_conversation(customer_id, payload.conversation_id)
        await self.cache.set_last_conversation(customer_id, conversation_id)

        _inbound_id, inserted = self.store.add_message_once(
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
            previous_reply = self.store.get_last_outbound_message(previous_conversation)
            delivery: dict | str = "duplicate_ignored"
            if previous_reply and previous_reply.get("delivery_status") in {"failed", "pending"}:
                # Retry a previously persisted response instead of discarding a provider failure
                # merely because the inbound webhook/event is being replayed.
                delivery = await self._deliver(
                    channel,
                    payload.sender,
                    payload.subject,
                    previous_reply["body"],
                )
                if isinstance(delivery, dict):
                    status = delivery.get("status", "failed")
                    self.store.update_message_delivery(
                        previous_reply["id"],
                        status,
                        provider_message_id=delivery.get("provider_id") or delivery.get("message_id"),
                        error=delivery.get("reason"),
                    )
                else:
                    self.store.update_message_delivery(previous_reply["id"], "disabled")
            return {
                "customer_id": customer_id,
                "conversation_id": previous_conversation,
                "channel": channel,
                "intent": "duplicate_event",
                "response": previous_reply["body"] if previous_reply else "This message was already processed.",
                "action": {"status": "duplicate_ignored"},
                "knowledge_sources": [],
                "delivery": delivery,
                "voice_output": {},
                "external_crm_sync": {"status": "not_repeated"},
            }

        self.crm.record_interaction(customer_id, channel, "inbound", payload.text, payload.subject)
        history = self.store.get_history(conversation_id)
        result = await self.workflow.ainvoke({
            "customer_id": customer_id,
            "conversation_id": conversation_id,
            "channel": channel,
            "message": payload.text,
            "history": history,
        })
        outbound_id = self.store.add_message(
            conversation_id=conversation_id,
            channel=channel,
            direction="outbound",
            body=result["response"],
            delivery_status="pending",
        )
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
        except Exception:
            logger.exception("Optional external CRM synchronization failed")
            external_crm_sync = {"status": "failed", "reason": "External CRM synchronization failed. Check server logs."}

        delivery = await self._deliver(
            channel,
            payload.sender,
            payload.subject,
            result["response"],
            result.get("voice_output", {}),
        )
        if isinstance(delivery, dict):
            status = delivery.get("status", "failed")
            self.store.update_message_delivery(
                outbound_id,
                status,
                provider_message_id=delivery.get("provider_id") or delivery.get("message_id"),
                error=delivery.get("reason"),
            )
        else:
            delivery_status = "disabled" if delivery == "not_sent_local_demo" else "ready"
            self.store.update_message_delivery(outbound_id, delivery_status)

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
