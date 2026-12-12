from __future__ import annotations

import asyncio
from types import SimpleNamespace
from urllib.parse import parse_qs

import httpx
import pytest

from app.config import Settings
from app.integrations.providers import TwilioProvider


def test_gmail_configuration_does_not_require_manually_entered_account_email():
    settings = Settings(
        _env_file=None,
        gmail_account_email=None,
        gmail_client_id="client-id",
        gmail_client_secret="client-secret",
        gmail_refresh_token="refresh-token",
    )
    assert settings.gmail_inbound_configured is True
    assert "gmail.readonly" in settings.gmail_scopes[0]


def test_gmail_modify_scope_is_only_requested_when_mark_read_is_enabled():
    settings = Settings(_env_file=None, gmail_mark_processed_read=True)
    assert settings.gmail_scopes == ["https://www.googleapis.com/auth/gmail.modify"]


def test_twilio_sends_the_actual_response_body(monkeypatch):
    observed: dict[str, str] = {}
    original_async_client = httpx.AsyncClient

    def mock_handler(request: httpx.Request) -> httpx.Response:
        form = parse_qs(request.content.decode("utf-8"))
        observed.update({key: values[0] for key, values in form.items()})
        return httpx.Response(201, json={"sid": "SM-test"}, request=request)

    transport = httpx.MockTransport(mock_handler)
    monkeypatch.setattr(
        "app.integrations.providers.httpx.AsyncClient",
        lambda **kwargs: original_async_client(transport=transport, **kwargs),
    )

    provider = TwilioProvider()
    provider.settings = SimpleNamespace(
        twilio_account_sid="AC00000000000000000000000000000000",
        twilio_auth_token="test-token",
        twilio_phone_number="+14155550100",
    )

    result = asyncio.run(provider.send_sms("+919876543210", "Your viewing is confirmed."))
    assert result["sid"] == "SM-test"
    assert observed["To"] == "+919876543210"
    assert observed["Body"] == "Your viewing is confirmed."
    assert observed["Body"] != "sms_appointment_reminders"


def test_twilio_rejects_invalid_recipient_before_calling_provider():
    provider = TwilioProvider()
    provider.settings = SimpleNamespace(
        twilio_account_sid="AC00000000000000000000000000000000",
        twilio_auth_token="test-token",
        twilio_phone_number="+14155550100",
    )
    with pytest.raises(ValueError, match="E.164"):
        asyncio.run(provider.send_sms("not-a-phone", "Hello"))


def test_public_portal_keeps_only_explicit_local_demo_slug(monkeypatch):
    import asyncio
    import app.main as main
    from app.schemas import InboundMessage

    calls = []

    async def fake_handle(channel, payload):
        calls.append((channel, payload.text))
        return {"status": "ok"}

    monkeypatch.setattr(main.handlers, "handle", fake_handle)
    monkeypatch.setattr(main.settings, "app_env", "development")
    monkeypatch.setattr(main.database_engine, "dialect", "sqlite")
    payload = InboundMessage(
        sender="+919876543210", text="Hello", organization_slug="elise-demo"
    )
    result = asyncio.run(main._handle_public_channel("sms", payload))
    assert result == {"status": "ok"}
    assert calls == [("sms", "Hello")]


def test_public_portal_rejects_unknown_local_demo_slug(monkeypatch):
    import asyncio
    import app.main as main
    from app.schemas import InboundMessage
    from fastapi import HTTPException

    monkeypatch.setattr(main.settings, "app_env", "development")
    monkeypatch.setattr(main.database_engine, "dialect", "sqlite")
    payload = InboundMessage(
        sender="+919876543210", text="Hello", organization_slug="another-business"
    )
    with pytest.raises(HTTPException) as exc:
        asyncio.run(main._handle_public_channel("sms", payload))
    assert exc.value.status_code == 503


def test_public_properties_keeps_local_demo_mode(monkeypatch):
    import asyncio
    import app.main as main

    monkeypatch.setattr(main.settings, "app_env", "development")
    monkeypatch.setattr(main.database_engine, "dialect", "sqlite")
    monkeypatch.setattr(main.crm, "list_properties", lambda: [{
        "id": "p1",
        "name": "Demo Property",
        "units": [
            {"id": "u1", "availability": "available"},
            {"id": "u2", "availability": "occupied"},
        ],
    }])
    result = asyncio.run(main.public_properties("elise-demo"))
    assert result["items"][0]["available_units"] == 1
    assert [unit["id"] for unit in result["items"][0]["units"]] == ["u1"]


def test_production_configuration_fails_closed_without_supabase_postgres(monkeypatch):
    import app.main as main

    monkeypatch.setattr(main.settings, "app_env", "production")
    monkeypatch.setattr(main.settings, "supabase_url", "https://project.supabase.co")
    monkeypatch.setattr(main.settings, "supabase_publishable_key", "publishable-test-key")
    monkeypatch.setattr(main.settings, "cors_origins", "https://app.example.com")
    monkeypatch.setattr(main.database_engine, "dialect", "sqlite")
    with pytest.raises(RuntimeError, match="Supabase PostgreSQL"):
        main.validate_production_configuration()


def test_duplicate_inbound_retries_previously_failed_saved_reply():
    import asyncio
    from types import SimpleNamespace
    from app.channels.handlers import ChannelHandlers
    from app.schemas import InboundMessage

    class StoreStub:
        def __init__(self):
            self.delivery_updates = []

        def resolve_customer(self, **kwargs):
            return "customer-1"

        def get_or_create_conversation(self, customer_id, conversation_id):
            return "conversation-1"

        def add_message_once(self, **kwargs):
            return "inbound-1", False

        def find_message_by_external_id(self, external_message_id):
            return {"conversation_id": "conversation-1"}

        def get_last_outbound_message(self, conversation_id):
            return {"id": "outbound-1", "body": "Your visit is confirmed.", "delivery_status": "failed"}

        def update_message_delivery(self, message_id, status, provider_message_id=None, error=None):
            self.delivery_updates.append((message_id, status, provider_message_id, error))

    class CacheStub:
        async def set_last_conversation(self, customer_id, conversation_id):
            return None

    store = StoreStub()
    handler = ChannelHandlers(store, workflow=object(), crm=object())
    handler.cache = CacheStub()

    async def fake_deliver(channel, recipient, subject, body, voice_output=None):
        assert channel == "sms"
        assert recipient == "+919876543210"
        assert body == "Your visit is confirmed."
        return {"status": "sent", "provider": "twilio", "provider_id": "SM-retry"}

    handler._deliver = fake_deliver
    result = asyncio.run(handler.handle("sms", InboundMessage(
        sender="+919876543210",
        text="Original customer message",
        external_message_id="SM-inbound-1",
    )))

    assert result["intent"] == "duplicate_event"
    assert result["delivery"]["status"] == "sent"
    assert store.delivery_updates == [("outbound-1", "sent", "SM-retry", None)]


def test_production_public_base_url_must_be_a_https_origin_without_path():
    with_path = Settings(_env_file=None, public_base_url="https://api.example.com/api")
    valid = Settings(_env_file=None, public_base_url="https://api.example.com")
    assert with_path.production_base_url_valid is False
    assert valid.production_base_url_valid is True


def test_twilio_configuration_requires_valid_account_sid_and_sender_number():
    provider = TwilioProvider()
    provider.settings = SimpleNamespace(
        twilio_account_sid="not-an-account-sid",
        twilio_auth_token="test-token",
        twilio_phone_number="not-a-number",
    )
    assert provider.configured is False


def test_brevo_configuration_rejects_wrong_provider_and_invalid_sender():
    from app.integrations.providers import BrevoProvider

    provider = BrevoProvider()
    provider.settings = SimpleNamespace(
        email_provider="sendgrid",
        email_provider_api_key="present",
        email_from="sender@example.com",
    )
    assert provider.configured is False
    provider.settings.email_provider = "brevo"
    provider.settings.email_from = "not-an-email"
    assert provider.configured is False
