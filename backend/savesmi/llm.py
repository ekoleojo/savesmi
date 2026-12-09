"""Model router wrapping google-genai with Guardian budget enforcement and structured JSON output."""

from __future__ import annotations

import logging
from typing import TypeVar

import psycopg
from pydantic import BaseModel

from . import guardian
from .config import get_settings

log = logging.getLogger("savesmi.llm")
T = TypeVar("T", bound=BaseModel)

# Rough USD per 1M tokens (input + output blended) for Guardian budget tracking.
# Conservative upper-bound estimates so the Guardian errs on the side of protecting your budget.
COST_PER_1M_TOKENS_USD: dict[str, float] = {
    "fast": 0.40,
    "strong": 2.50,
}


def available() -> bool:
    return bool(get_settings().gemini_api_key)


def _model_for_tier(tier: str) -> str:
    s = get_settings()
    if tier == "strong":
        return s.model_strong
    return s.model_fast


def generate_structured(
    conn: psycopg.Connection,
    *,
    agent_id: str,
    tier: str,
    prompt: str,
    schema: type[T],
    estimated_usd: float = 0.005,
    message_id: str | None = None,
) -> tuple[T, int, float]:
    """Call Gemini with a Pydantic response_schema, enforcing Guardian caps and logging spend.

    Returns (parsed_model, total_tokens, actual_usd).
    Raises RuntimeError if GEMINI_API_KEY is not configured, or GuardianBlock if capped.
    """
    settings = get_settings()
    if not settings.gemini_api_key:
        raise RuntimeError("GEMINI_API_KEY is not configured")

    # Guardian check BEFORE spending a single token.
    guardian.check_ai_call(conn, agent_id, estimated_usd)

    from google import genai
    from google.genai import types

    model_name = _model_for_tier(tier)
    client = genai.Client(api_key=settings.gemini_api_key)
    resp = client.models.generate_content(
        model=model_name,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
            temperature=0.2,
        ),
    )

    usage = getattr(resp, "usage_metadata", None)
    total_tokens = int(getattr(usage, "total_token_count", 0) or 0)
    rate = COST_PER_1M_TOKENS_USD.get(tier, 0.50)
    actual_usd = round((total_tokens / 1_000_000) * rate, 6) if total_tokens else estimated_usd

    guardian.record_spend(
        conn,
        agent_id,
        actual_usd,
        tokens=total_tokens,
        model=model_name,
        message_id=message_id,
        note=f"{tier}:{schema.__name__}",
    )

    parsed = schema.model_validate_json(resp.text)
    return parsed, total_tokens, actual_usd
