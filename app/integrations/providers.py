from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
from app.config import get_settings


class ProviderConfigurationError(RuntimeError):
    pass


class TwilioProvider:
    def __init__(self):
        self.settings = get_settings()

    @property
    def configured(self) -> bool:
        return bool(self.settings.twilio_account_sid and self.settings.twilio_auth_token and self.settings.twilio_phone_number)

    
    async def send_sms(self, to: str, body: str) -> dict[str, Any]:
        if not self.configured:
            raise ProviderConfigurationError(
                "Twilio SMS is not configured"
            )
    
        url = (
            f"https://api.twilio.com/2010-04-01/"
            f"Accounts/{self.settings.twilio_account_sid}/Messages.json"
        )
    
        # Twilio Trial-approved predefined message template
        trial_template = "sms_appointment_reminders"
    
        payload = {
            "To": to,
            "From": self.settings.twilio_phone_number,
            "Body": trial_template,
        }
    
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                url,
                data=payload,
                auth=(
                    self.settings.twilio_account_sid,
                    self.settings.twilio_auth_token,
                ),
            )
    
            if response.is_error:
                try:
                    error_data = response.json()
                except ValueError:
                    error_data = {"message": response.text}
    
                raise RuntimeError(
                    f"Twilio API Error {response.status_code}: "
                    f"Code={error_data.get('code')}, "
                    f"Message={error_data.get('message')}, "
                    f"More info={error_data.get('more_info')}"
                )
    
            return response.json()



    def validate_webhook(self, url: str, form_data: dict[str, str], signature: str | None) -> bool:
        if not self.settings.twilio_auth_token or not signature:
            return False
        try:
            from twilio.request_validator import RequestValidator
            return RequestValidator(self.settings.twilio_auth_token).validate(url, form_data, signature)
        except ImportError:
            return False

class BrevoProvider:
    def __init__(self):
        self.settings = get_settings()

    @property
    def configured(self) -> bool:
        return bool(
            self.settings.email_provider_api_key
            and self.settings.email_from
        )

    async def send_email(
        self,
        to: str,
        subject: str,
        body: str,
    ) -> dict[str, Any]:

        if not self.configured:
            raise ProviderConfigurationError(
                "Email delivery requires EMAIL_PROVIDER_API_KEY and EMAIL_FROM"
            )

        if self.settings.email_provider.lower() != "brevo":
            raise ProviderConfigurationError(
                f"Unsupported EMAIL_PROVIDER: {self.settings.email_provider}"
            )

        payload = {
            "sender": {
                "name": "ELISE AI",
                "email": self.settings.email_from,
            },
            "to": [
                {"email": to}
            ],
            "subject": subject or "A message from Elise AI",
            "textContent": body,
        }

        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                "https://api.brevo.com/v3/smtp/email",
                headers={
                    "api-key": self.settings.email_provider_api_key,
                    "accept": "application/json",
                    "content-type": "application/json",
                },
                json=payload,
            )

            if response.is_error:
                raise RuntimeError(
                    f"Brevo Error {response.status_code}: {response.text}"
                )

            result = response.json()

            return {
                "status_code": response.status_code,
                "message_id": result.get("messageId"),
            }


class DeepgramSTT:
    def __init__(self):
        self.settings = get_settings()

    async def transcribe(
        self,
        audio: bytes,
        content_type: str = "audio/wav",
        model: str = "nova-2",
        language: str = "en-IN",
    ) -> dict[str, Any]:

        if not self.settings.deepgram_api_key:
            raise ProviderConfigurationError(
                "DEEPGRAM_API_KEY is not configured"
            )

        # Indian property-domain vocabulary for Nova-2.
        keywords = [
            "Elise:1.5",
            "Powai:1.5",
            "Panvel:1.5",
            "MahaRERA:1.5",
        ]

        # Configure Deepgram transcription parameters.
        params = [
            ("model", model),
            ("language", language),
            ("smart_format", "true"),
        ]

        params.extend(
            ("keywords", keyword)
            for keyword in keywords
        )

        async with httpx.AsyncClient(timeout=90) as client:
            response = await client.post(
                "https://api.deepgram.com/v1/listen",
                params=params,
                headers={
                    "Authorization": (
                        f"Token {self.settings.deepgram_api_key}"
                    ),
                    "Content-Type": content_type,
                },
                content=audio,
            )

            response.raise_for_status()
            payload = response.json()

        alternatives = (
            payload.get("results", {})
            .get("channels", [{}])[0]
            .get("alternatives", [])
        )

        transcript = (
            alternatives[0].get("transcript", "")
            if alternatives
            else ""
        )

        confidence = (
            alternatives[0].get("confidence")
            if alternatives
            else None
        )

        return {
            "transcript": transcript,
            "confidence": confidence,
            "provider": "deepgram",
            "model": model,
            "language": language,
            "raw": payload,
        }




class EdgeTTS:
    def __init__(self):
        self.settings = get_settings()

    async def synthesize(
        self,
        text: str,
        output_path: str | Path,
        voice_id: str | None = None,
    ) -> Path:
        import edge_tts

        voice = voice_id or self.settings.edge_tts_voice

        if not voice:
            raise ProviderConfigurationError("EDGE_TTS_VOICE is not configured")

        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)

        communicate = edge_tts.Communicate(
            text,
            voice,
        )

        await communicate.save(str(path))
        return path


class RedisSessionCache:
    """Optional cache. The relational database remains the source of truth."""
    def __init__(self):
        self.settings = get_settings()
        self._client = None

    async def _get_client(self):
        if not self.settings.redis_url:
            return None
        if self._client is None:
            try:
                from redis.asyncio import Redis
                self._client = Redis.from_url(self.settings.redis_url, decode_responses=True)
            except ImportError:
                return None
        return self._client

    async def set_last_conversation(self, customer_id: str, conversation_id: str) -> None:
        client = await self._get_client()
        if client:
            await client.set(f"elise:customer:{customer_id}:last_conversation", conversation_id, ex=86400)

    async def close(self) -> None:
        if self._client:
            await self._client.aclose()


class GenericPropertyCRMAdapter:
    """Opt-in REST adapter; client-specific field mapping must be agreed before enabling."""
    def __init__(self):
        self.settings = get_settings()

    async def push_event(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        if not self.settings.crm_base_url or not self.settings.crm_api_key:
            return {"status": "not_configured"}
        url = self.settings.crm_base_url.rstrip("/") + "/events"
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(url, headers={"Authorization": f"Bearer {self.settings.crm_api_key}"}, json={"type": event_type, "data": payload})
            if response.is_error:
                raise RuntimeError(
                    f"External CRM adapter error {response.status_code}: {response.text}"
                        )
            return {"status": "sent", "status_code": response.status_code}


class GenericCalendarAdapter:
    """Calendar integration boundary; live event creation needs provider OAuth/API mapping."""
    def __init__(self):
        self.settings = get_settings()

    @property
    def configured(self) -> bool:
        return bool(self.settings.calendar_api_url and self.settings.calendar_api_key)

    async def create_event(self, event: dict[str, Any]) -> dict[str, Any]:
        if not self.configured:
            return {"status": "local_only", "reason": "Calendar provider credentials or API URL are not configured"}
        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(self.settings.calendar_api_url, headers={"Authorization": f"Bearer {self.settings.calendar_api_key}"}, json=event)
            response.raise_for_status()
            return {"status": "created", "provider_response": response.json()}
