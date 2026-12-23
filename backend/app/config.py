"""Application settings, read from environment variables or a local .env file.

Secrets such as the JWT key are never hard-coded (NFR-4). Copy .env.example
to .env and fill in real values.
"""

from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Secrets that are public in this repository and must never sign real tokens.
KNOWN_PUBLIC_SECRETS = {
    "dev-only-secret-change-me-in-your-env-file",  # the old built-in default
    "change-me-to-a-long-random-string",  # the .env.example placeholder
}
MIN_SECRET_LENGTH = 32


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./eventtracker.db"
    jwt_secret: str = ""
    jwt_ttl_days: int = 7  # FR-2: sessions last up to 7 days

    # Sender of alert emails and organizer of calendar invites (FR-23)
    mail_from: str = "no-reply@eventtracker.example"

    # How alerts are sent (NFR-10). "console" only logs them.
    email_notifier: Literal["console", "off"] = "console"
    sms_notifier: Literal["console", "off"] = "console"
    # Address of the web app, used for links in alerts
    app_url: str = "http://localhost:5173"

    # FR-2 / FR-7: block after 5 failures within 15 minutes
    rate_limit_max_attempts: int = 5
    rate_limit_window_minutes: int = 15

    @field_validator("jwt_secret")
    @classmethod
    def _require_strong_secret(cls, value: str) -> str:
        if len(value) < MIN_SECRET_LENGTH or value in KNOWN_PUBLIC_SECRETS:
            raise ValueError(
                "JWT_SECRET is missing or insecure. Put a random value of at least "
                f"{MIN_SECRET_LENGTH} characters in backend/.env, for example the output of: "
                'python -c "import secrets; print(secrets.token_urlsafe(32))"'
            )
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
