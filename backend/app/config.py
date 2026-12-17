"""Runtime configuration, read from environment variables (prefix CASHLOOP_)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CASHLOOP_", env_file=".env", extra="ignore")

    database_url: str = "sqlite:///./cashloop.db"
    cors_origins: list[str] = ["http://localhost:3000"]

    # Synthetic ERP data
    seed: int = 42
    order_count: int = 600
    as_of: date | None = None  # freeze "today" for reproducible demos and tests

    # Governance: anything at or above this value needs a human sign-off
    approval_threshold: Decimal = Decimal("25000.00")

    # Optional LLM. Without a key the deterministic playbook reasoner is used.
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"

    def today(self) -> date:
        return self.as_of or date.today()


@lru_cache
def get_settings() -> Settings:
    return Settings()
