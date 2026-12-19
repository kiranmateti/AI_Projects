"""Settings, all read from environment variables (.env locally, secrets in the cloud)."""

from functools import lru_cache

from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class ModelConfig(BaseModel):
    """Connection settings for one AI role, so each role can use any provider."""

    provider: str = ""
    base_url: str = ""
    api_key: str = ""
    model: str = ""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    app_env: str = "local"
    log_level: str = "INFO"

    # Database
    postgres_user: str = "pantry"
    postgres_password: str = ""
    postgres_db: str = "pantry"
    postgres_host: str = "postgres"
    postgres_port: int = 5432
    # Optional full URL (DATABASE_URL), overrides the parts above
    database_url_override: str = Field("", validation_alias="DATABASE_URL")

    # Redis
    redis_url: str = "redis://redis:6379/0"

    # WhatsApp Cloud API
    whatsapp_verify_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""
    whatsapp_business_account_id: str = ""
    whatsapp_graph_version: str = "v26.0"

    # AI roles (used from phase 2)
    chat_provider: str = ""
    chat_base_url: str = ""
    chat_api_key: str = ""
    chat_model: str = ""
    guard_provider: str = ""
    guard_base_url: str = ""
    guard_api_key: str = ""
    guard_model: str = ""
    vision_provider: str = ""
    vision_base_url: str = ""
    vision_api_key: str = ""
    vision_model: str = ""
    embed_provider: str = ""
    embed_base_url: str = ""
    embed_api_key: str = ""
    embed_model: str = ""
    embed_dimensions: int | None = None
    stt_provider: str = ""
    stt_api_key: str = ""
    stt_model: str = ""

    # Langfuse (used from phase 2)
    langfuse_public_key: str = ""
    langfuse_secret_key: str = ""
    langfuse_host: str = "https://cloud.langfuse.com"

    @property
    def database_url(self) -> str:
        if self.database_url_override:
            return self.database_url_override
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    def model_for(self, role: str) -> ModelConfig:
        """Model settings for a role: chat, guard, vision or embed."""
        return ModelConfig(
            provider=getattr(self, f"{role}_provider"),
            base_url=getattr(self, f"{role}_base_url"),
            api_key=getattr(self, f"{role}_api_key"),
            model=getattr(self, f"{role}_model"),
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
