"""Shared foundations: settings, database plumbing and exact money arithmetic."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="CASHLOOP_", env_file=".env", extra="ignore")

    # Hosted Postgres providers (Neon, Supabase, Vercel) set a plain DATABASE_URL.
    database_url: str = Field(
        "sqlite:///./cashloop.db",
        validation_alias=AliasChoices("CASHLOOP_DATABASE_URL", "DATABASE_URL"),
    )
    cors_origins: list[str] = ["http://localhost:3000"]

    # Synthetic ERP data
    seed: int = 42
    order_count: int = 600
    as_of: date | None = None  # freeze "today" for reproducible demos and tests

    # Governance: anything at or above this value needs a human sign-off
    approval_threshold: Decimal = Decimal("25000.00")

    # Optional LLM. Without a key the deterministic playbook reasoner is used.
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.8-flash"
    gemini_fallback_model: str | None = "gemini-3.5-flash-lite"

    @field_validator("database_url")
    @classmethod
    def _use_psycopg(cls, url: str) -> str:
        """Providers hand out postgres:// URLs; SQLAlchemy needs the psycopg 3 driver named."""
        for prefix in ("postgres://", "postgresql://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url

    def today(self) -> date:
        return self.as_of or date.today()


@lru_cache
def get_settings() -> Settings:
    return Settings()


CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def money(value: Decimal | int | str) -> Decimal:
    """Normalise a value to two decimal places using banker-safe half-up rounding."""
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def total(values: Iterable[Decimal]) -> Decimal:
    return money(sum(values, ZERO))


def pct(part: Decimal | int, whole: Decimal | int) -> float:
    """Percentage rounded to one decimal; 0 when the denominator is 0."""
    if not whole:
        return 0.0
    return round(float(Decimal(part) / Decimal(whole) * 100), 1)


class Base(DeclarativeBase):
    pass


def make_engine(url: str) -> Engine:
    kwargs: dict = {"pool_pre_ping": True}
    if url.startswith("sqlite"):
        kwargs["connect_args"] = {"check_same_thread": False}
    return create_engine(url, **kwargs)


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
