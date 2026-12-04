from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    database_path: str = "data/elise_local.db"
    database_url: str | None = None
    timezone: str = "Asia/Kolkata"

    # Groq's OpenAI-compatible chat endpoint is selected automatically for gsk_* keys.
    llm_api_key: str | None = None
    llm_base_url: str | None = None
    llm_model: str = "openai/gpt-oss-20b"
    llm_temperature: float = 0.2

    supabase_url: str | None = None
    supabase_publishable_key: str | None = None
    supabase_service_role_key: str | None = None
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
    # Gmail inbound email integration
    inbound_email_provider: str = "gmail"
    gmail_account_email: str | None = None
    gmail_client_id: str | None = None
    gmail_client_secret: str | None = None
    gmail_refresh_token: str | None = None
    gmail_poll_interval_seconds: int = 60
    gmail_max_results: int = 20
    gmail_mark_processed_read: bool = False
    gmail_search_query: str = "in:inbox newer_than:7d -from:me"
    public_base_url: str | None = None
    auto_send_messages: bool = True
    voice_tts_enabled: bool = False
    crm_base_url: str | None = None
    crm_api_key: str | None = None
    calendar_provider: str | None = None
    calendar_api_key: str | None = None
    calendar_api_url: str | None = None
    embedding_model: str = "BAAI/bge-small-en-v1.5"

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    @property
    def database_file(self) -> Path:
        path = Path(self.database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path

    @property
    def effective_llm_base_url(self) -> str | None:
        if self.llm_base_url:
            return self.llm_base_url
        if self.llm_api_key and self.llm_api_key.startswith("gsk_"):
            return "https://api.groq.com/openai/v1"
        return None
    
    @property
    def gmail_inbound_configured(self) -> bool:
        return bool(
        self.gmail_account_email
        and self.gmail_client_id
        and self.gmail_client_secret
        and self.gmail_refresh_token
                )
    
    @property
    def effective_llm_model(self) -> str:
        if self.llm_api_key and self.llm_api_key.startswith("gsk_") and self.llm_model == "gpt-4o-mini":
            return "openai/gpt-oss-20b"
        return self.llm_model


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
