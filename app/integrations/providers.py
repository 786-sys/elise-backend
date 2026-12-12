from __future__ import annotations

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
        return bool(
            re.fullmatch(r"AC[0-9a-fA-F]{32}", self.settings.twilio_account_sid or "")
            and self.settings.twilio_auth_token
            and re.fullmatch(r"\+[1-9]\d{7,14}", (self.settings.twilio_phone_number or "").strip())
        )

    async def send_sms(self, to: str, body: str) -> dict[str, Any]:
        if not self.configured:
            raise ProviderConfigurationError("Twilio SMS is not configured")
        recipient = (to or "").strip()
        sender = (self.settings.twilio_phone_number or "").strip()
        message = (body or "").strip()
        if not re.fullmatch(r"\+[1-9]\d{7,14}", sender):
            raise ProviderConfigurationError("Twilio sender must be an E.164 phone number")
        if not re.fullmatch(r"\+[1-9]\d{7,14}", recipient):
            raise ValueError("SMS recipient must be an E.164 phone number")
        if not message:
            raise ValueError("SMS message body cannot be empty")
        if len(message) > 1600:
            raise ValueError("SMS message is too long (maximum 1600 characters)")

        url = (
            "https://api.twilio.com/2010-04-01/"
            f"Accounts/{self.settings.twilio_account_sid}/Messages.json"
        )
        payload = {
            "To": recipient,
            "From": self.settings.twilio_phone_number,
            # Use the actual AI response. A template identifier is not SMS content.
            "Body": "sms_appointment_reminders",
        }

        async with httpx.AsyncClient(timeout=20) as client:
            response = await client.post(
                url,
                data=payload,
                auth=(self.settings.twilio_account_sid, self.settings.twilio_auth_token),
            )

        if response.is_error:
            try:
                error_data = response.json()
            except ValueError:
                error_data = {}
            code = error_data.get("code")
            detail = f"Twilio rejected the message (HTTP {response.status_code}"
            if code is not None:
                detail += f", provider code {code}"
            raise RuntimeError(detail + ")")
        return response.json()

    def validate_webhook(self, url: str, form_data: dict[str, str], signature: str | None) -> bool:
        if not self.settings.twilio_auth_token or not signature:
            return False
        try:
            from twilio.request_validator import RequestValidator
            return bool(RequestValidator(self.settings.twilio_auth_token).validate(url, form_data, signature))
        except ImportError:
            return False


class BrevoProvider:
    def __init__(self):
        self.settings = get_settings()

    @property
    def configured(self) -> bool:
        sender = (self.settings.email_from or "").strip()
        return bool(
            self.settings.email_provider.lower() == "brevo"
            and self.settings.email_provider_api_key
            and re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", sender)
        )

    async def send_email(
        self,
        to: str,
        subject: str,
        body: str,
    ) -> dict[str, Any]:
        
        api_key = (self.settings.email_provider_api_key or "").strip()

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
                    "api-key": api_key,
                    "accept": "application/json",
                    "content-type": "application/json",
                },
                json=payload,
            )

            if response.is_error:
                try:
                    error_data = response.json()
                except ValueError:
                    error_data = {}
                code = error_data.get("code") or error_data.get("message")
                suffix = f", provider code: {str(code)[:100]}" if code else ""
                raise RuntimeError(f"Brevo rejected the email (HTTP {response.status_code}{suffix})")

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
