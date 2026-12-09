"""Runtime configuration, read once from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache


def _bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class Settings:
    env: str = field(default_factory=lambda: os.getenv("SAVESMI_ENV", "local"))
    database_url: str = field(
        default_factory=lambda: os.getenv(
            "DATABASE_URL", "postgresql://savesmi:savesmi@localhost:5432/savesmi"
        )
    )
    # "local": messages are delivered in-process from the Postgres outbox.
    # "pubsub": messages are also published to Google Pub/Sub and delivered via push.
    bus_backend: str = field(default_factory=lambda: os.getenv("BUS_BACKEND", "local"))
    gcp_project: str | None = field(default_factory=lambda: os.getenv("GCP_PROJECT"))
    pubsub_topic: str = field(default_factory=lambda: os.getenv("PUBSUB_TOPIC", "savesmi-events"))
    pubsub_push_audience: str | None = field(default_factory=lambda: os.getenv("PUBSUB_PUSH_AUDIENCE"))
    scheduler_invoker_email: str | None = field(
        default_factory=lambda: os.getenv("SCHEDULER_INVOKER_EMAIL")
    )

    owner_email: str = field(default_factory=lambda: os.getenv("OWNER_EMAIL", "e.koleojo@gmail.com"))
    firebase_project_id: str | None = field(default_factory=lambda: os.getenv("FIREBASE_PROJECT_ID"))
    # Local development only: lets Mission Control call the API without Firebase.
    # Refused unless SAVESMI_ENV == "local".
    dev_auth_bypass: bool = field(default_factory=lambda: _bool("DEV_AUTH_BYPASS"))
    cors_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",") if o.strip()
        )
    )

    gemini_api_key: str | None = field(
        default_factory=lambda: (
            os.getenv("SAVESMI_GEMINI_RAW_KEY")
            or os.getenv("SAVESMI_GEMINI_KEY_V2")
            or os.getenv("SAVESMI_GEMINI_API_KEY")
            or os.getenv("GEMINI_API_KEY")
        )
    )
    model_fast: str = field(default_factory=lambda: os.getenv("MODEL_FAST", "gemini-4-hydrogen"))
    model_strong: str = field(default_factory=lambda: os.getenv("MODEL_STRONG", "gemini-4-neon"))

    telegram_bot_token: str | None = field(default_factory=lambda: os.getenv("TELEGRAM_BOT_TOKEN"))

    def require_safe(self) -> None:
        if self.dev_auth_bypass and self.env != "local":
            raise RuntimeError("DEV_AUTH_BYPASS is only allowed when SAVESMI_ENV=local")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    s = Settings()
    s.require_safe()
    return s
