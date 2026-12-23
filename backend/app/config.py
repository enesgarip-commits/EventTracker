"""Application settings, read from environment variables or a local .env file.

Secrets such as the JWT key are never hard-coded (NFR-4). Copy .env.example
to .env and fill in real values.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Secrets that are public in this repository and must never sign real tokens.
KNOWN_PUBLIC_SECRETS = {
    "dev-only-secret-change-me-in-your-env-file",  # the old built-in default
    "change-me-to-a-long-random-string",  # the .env.example placeholder
}
MIN_SECRET_LENGTH = 32

# Placeholder sender: fine for the console, but no provider accepts it.
DEFAULT_MAIL_FROM = "no-reply@eventtracker.example"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        hide_input_in_errors=True,  # start-up errors must not print the secrets
    )

    database_url: str = "sqlite:///./eventtracker.db"
    jwt_secret: str = ""
    jwt_ttl_days: int = 7  # FR-2: sessions last up to 7 days

    # Sender of alert emails and organizer of calendar invites (FR-23)
    mail_from: str = DEFAULT_MAIL_FROM

    # How alerts are sent (NFR-10). "console" only logs them.
    email_notifier: Literal["console", "brevo", "off"] = "console"
    brevo_api_key: SecretStr = SecretStr("")
    sms_notifier: Literal["console", "android", "off"] = "console"
    # The Android phone that sends the SMS, as its SMS Gateway app shows them
    sms_gateway_url: str = ""
    sms_gateway_username: str = ""
    sms_gateway_password: SecretStr = SecretStr("")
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

    @model_validator(mode="after")
    def _require_brevo_settings(self) -> "Settings":
        if self.email_notifier != "brevo":
            return self
        if not self.brevo_api_key.get_secret_value():
            raise ValueError(
                "EMAIL_NOTIFIER=brevo needs BREVO_API_KEY. Create an API key in Brevo and "
                "put it in backend/.env, or set EMAIL_NOTIFIER=console."
            )
        if self.mail_from in ("", DEFAULT_MAIL_FROM):
            raise ValueError(
                "EMAIL_NOTIFIER=brevo needs MAIL_FROM. Put the address of a sender that is "
                "verified in Brevo in backend/.env, or set EMAIL_NOTIFIER=console."
            )
        return self

    @model_validator(mode="after")
    def _require_sms_gateway_settings(self) -> "Settings":
        if self.sms_notifier != "android":
            return self
        if not self.sms_gateway_url.startswith(("http://", "https://")):
            raise ValueError(
                "SMS_NOTIFIER=android needs SMS_GATEWAY_URL, such as http://192.168.1.30:8080. "
                "Put the address that the SMS Gateway app shows in backend/.env, or set "
                "SMS_NOTIFIER=console."
            )
        if not (self.sms_gateway_username and self.sms_gateway_password.get_secret_value()):
            raise ValueError(
                "SMS_NOTIFIER=android needs SMS_GATEWAY_USERNAME and SMS_GATEWAY_PASSWORD. Put "
                "the values that the SMS Gateway app shows in backend/.env, or set "
                "SMS_NOTIFIER=console."
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
