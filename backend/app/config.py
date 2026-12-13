"""Application settings, read from environment variables or a local .env file.

Secrets such as the JWT key are never hard-coded (NFR-4). Copy .env.example
to .env and fill in real values.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./eventtracker.db"
    jwt_secret: str = "dev-only-secret-change-me-in-your-env-file"
    jwt_ttl_days: int = 7  # FR-2: sessions last up to 7 days

    # FR-2 / FR-7: block after 5 failures within 15 minutes
    rate_limit_max_attempts: int = 5
    rate_limit_window_minutes: int = 15


@lru_cache
def get_settings() -> Settings:
    return Settings()
