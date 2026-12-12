from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    cors_origins: str = ""
    seed_demo_data: bool = False
    database_path: str = "data/elise_local.db"
    database_url: str | None = None
    timezone: str = "Asia/Kolkata"

    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "openai/gpt-oss-20b"
    llm_temperature: float = 0.2

    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_jwt_audience: str = "authenticated"
    redis_url: str | None = None

    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_phone_number: str | None = None
    deepgram_api_key: str | None = None
    edge_tts_voice: str = "en-IN-NeerjaNeural"
    email_provider: str = "brevo"
    email_provider_api_key: str | None = None
    email_from: str | None = None
    inbound_webhook_token: str | None = None

    inbound_email_provider: str = "gmail"
    gmail_account_email: str | None = None
    gmail_client_id: str | None = None
    gmail_client_secret: str | None = None
    gmail_refresh_token: str | None = None
    gmail_poll_interval_seconds: int = 60
    gmail_max_results: int = 20
    gmail_mark_processed_read: bool = False
    gmail_search_query: str = "in:inbox newer_than:30d -from:me"

    public_base_url: str | None = None
    auto_send_messages: bool = False
    voice_tts_enabled: bool = False
    crm_base_url: str | None = None
    crm_api_key: str | None = None
    calendar_provider: str | None = None
    calendar_api_key: str | None = None
    calendar_api_url: str | None = None
    embedding_model: str = "BAAI/bge-small-en-v1.5"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    @field_validator("app_env")
    @classmethod
    def normalize_app_env(cls, value: str) -> str:
        return value.strip().lower()

    @property
    def database_file(self) -> Path:
        path = Path(self.database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def allowed_origins(self) -> list[str]:
        configured = [item.strip().rstrip("/") for item in self.cors_origins.split(",") if item.strip()]
        defaults = [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
        ]
        # Production origins are explicit; local origins remain available for development.
        return list(dict.fromkeys(configured + (defaults if self.app_env != "production" else [])))

    @property
    def effective_llm_base_url(self) -> str | None:
        if self.llm_base_url:
            return self.llm_base_url
        if self.llm_api_key and self.llm_api_key.startswith("gsk_"):
            return "https://api.groq.com/openai/v1"
        return None

    @property
    def gmail_inbound_configured(self) -> bool:
        # Gmail's account address is fetched from users.getProfile after OAuth.
        return bool(self.gmail_client_id and self.gmail_client_secret and self.gmail_refresh_token)

    @property
    def gmail_scopes(self) -> list[str]:
        scopes = ["https://www.googleapis.com/auth/gmail.readonly"]
        if self.gmail_mark_processed_read:
            scopes = ["https://www.googleapis.com/auth/gmail.modify"]
        return scopes

    @property
    def effective_llm_model(self) -> str:
        if self.llm_api_key and self.llm_api_key.startswith("gsk_") and self.llm_model == "gpt-4o-mini":
            return "openai/gpt-oss-20b"
        return self.llm_model

    @property
    def production_base_url_valid(self) -> bool:
        if not self.public_base_url:
            return False
        parsed = urlsplit(self.public_base_url)
        return (
            parsed.scheme == "https"
            and bool(parsed.netloc)
            and parsed.path in {"", "/"}
            and not parsed.query
            and not parsed.fragment
            and not parsed.username
            and not parsed.password
        )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
