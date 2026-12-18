"""Settings loaded from environment variables or a local .env file."""
from __future__ import annotations

import json
from functools import lru_cache

from pydantic import BaseModel, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class NumberProfile(BaseModel):
    """Per business phone number settings, keyed by Meta's phone number ID."""

    label: str = "default"
    timezone: str = "America/New_York"
    # "MDY" for US style dates (12/20), "DMY" for India/UK style dates (20/12).
    date_order: str = "MDY"
    # Approved Utility template used for the daily digest outside the 24h window.
    digest_template: str = "pantry_expiry_digest"
    template_language: str = "en_US"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Meta / WhatsApp Cloud API
    whatsapp_token: str = ""
    whatsapp_app_secret: str = ""
    whatsapp_verify_token: str = ""
    graph_api_version: str = "v23.0"
    graph_api_base: str = "https://graph.facebook.com"
    # JSON object: {"<phone_number_id>": {"label": "US", "timezone": "America/New_York", "date_order": "MDY"}}
    phone_numbers: dict[str, NumberProfile] = Field(default_factory=dict)
    # Skip signature checks. Only for local tests, never in production.
    skip_signature_check: bool = False

    # WhatsApp login codes for the mobile app (an approved Authentication template).
    otp_whatsapp_template: str = "pantry_login_code"
    otp_template_language: str = "en_US"
    # Business number that sends login codes. Empty means the first entry in PHONE_NUMBERS.
    otp_sender_phone_number_id: str = ""

    # Mobile app API auth
    # Long random string, required in production. Signs access tokens (HS256).
    jwt_secret: str = ""
    access_token_minutes: int = 30
    refresh_token_days: int = 60
    otp_ttl_minutes: int = 5
    otp_max_attempts: int = 5
    otp_resend_seconds: int = 30
    otp_max_per_hour: int = 5
    # Log login codes instead of sending them. Local development only.
    otp_dev_log: bool = False
    # Browser origins allowed to call the API (a web front end). Native apps don't need this.
    cors_origins: list[str] = Field(default_factory=list)
    max_upload_bytes: int = 10 * 1024 * 1024

    # Claude
    anthropic_model: str = "claude-opus-5-5"
    ai_enabled: bool = True

    # Storage
    database_url: str = "sqlite:///./pantry.db"

    # Behaviour
    batch_window_seconds: float = 4.0  # collect a burst of photos into one reply
    digest_hour: int = 8  # local hour for the daily digest
    expiring_soon_days: int = 3
    openfoodfacts_base: str = "https://world.openfoodfacts.org"
    user_agent: str = "PantryPal/0.2 (pantry assistant)"

    @field_validator("phone_numbers", mode="before")
    @classmethod
    def _parse_numbers(cls, v):
        if isinstance(v, str):
            return json.loads(v) if v.strip() else {}
        return v

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_origins(cls, v):
        if isinstance(v, str):
            v = v.strip()
            return json.loads(v) if v.startswith("[") else [o.strip() for o in v.split(",") if o.strip()]
        return v

    @property
    def otp_sender(self) -> str | None:
        return self.otp_sender_phone_number_id or next(iter(self.phone_numbers), None)

    def profile_for(self, phone_number_id: str | None) -> NumberProfile:
        if phone_number_id and phone_number_id in self.phone_numbers:
            return self.phone_numbers[phone_number_id]
        return NumberProfile()


@lru_cache
def get_settings() -> Settings:
    return Settings()
