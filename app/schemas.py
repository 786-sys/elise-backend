from typing import Literal
from pydantic import BaseModel, Field, field_validator

Channel = Literal["voice", "sms", "email"]


class InboundMessage(BaseModel):
    sender: str = Field(min_length=3, max_length=320, description="Phone number or email address")
    text: str = Field(min_length=1, max_length=12000)
    customer_id: str | None = None
    conversation_id: str | None = None
    display_name: str | None = Field(default=None, max_length=120)
    subject: str | None = Field(default=None, max_length=300)
    external_message_id: str | None = None
    organization_slug: str | None = Field(default=None, min_length=2, max_length=120)
    # Opaque bearer token issued by the backend for anonymous browser continuity.
    # Browser-supplied customer_id and conversation_id are never trusted.
    public_session_token: str | None = Field(default=None, min_length=40, max_length=200)
    property_id: str | None = Field(default=None, min_length=1, max_length=120)

    @field_validator("text")
    @classmethod
    def strip_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message text cannot be empty")
        return cleaned


class ContactLinkRequest(BaseModel):
    contact_type: Literal["phone", "email"]
    value: str = Field(min_length=3, max_length=320)


class InboundResponse(BaseModel):
    customer_id: str
    conversation_id: str
    channel: Channel
    intent: str
    response: str
    action: dict = Field(default_factory=dict)
    knowledge_sources: list[str] = Field(default_factory=list)
    delivery: str | dict = "not_sent_local_demo"
    voice_output: dict = Field(default_factory=dict)
    external_crm_sync: dict = Field(default_factory=dict)
    public_session_token: str | None = None
