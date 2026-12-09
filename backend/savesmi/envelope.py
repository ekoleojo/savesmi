"""The standard message envelope every agent uses (blueprint section 3.1)."""

from __future__ import annotations

import secrets
import time
from datetime import UTC, datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Priority = Literal["low", "normal", "high", "urgent"]

# Message types whose payload must carry evidence (the "no claim without evidence" rule).
EVIDENCE_REQUIRED: frozenset[str] = frozenset({"signal.detected", "proposal.created"})

# Known message types. Unknown types are rejected so typos can't silently drop work.
MESSAGE_TYPES: frozenset[str] = frozenset(
    {
        "run.started",
        "run.completed",
        "signal.detected",
        "proposal.created",
        "proposal.recommendation",
        "proposal.forecast",
        "proposal.revise",
        "decision.made",
        "product.published",
        "campaign.drafted",
        "brief.daily",
        "guardian.alert",
    }
)

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_id(prefix: str = "msg") -> str:
    """Time-sortable id: prefix + 10 chars of ms timestamp + 8 random chars (ULID-like)."""
    ms = int(time.time() * 1000)
    ts = ""
    for _ in range(10):
        ts = _CROCKFORD[ms & 31] + ts
        ms >>= 5
    rnd = "".join(secrets.choice(_CROCKFORD) for _ in range(8))
    return f"{prefix}_{ts}{rnd}"


class Evidence(BaseModel):
    source: str = Field(min_length=3, max_length=500)
    captured_at: datetime
    note: str | None = Field(default=None, max_length=500)


class Cost(BaseModel):
    tokens: int = Field(default=0, ge=0)
    usd: float = Field(default=0.0, ge=0)


class Envelope(BaseModel):
    id: str = Field(default_factory=new_id)
    type: str
    from_agent: str = Field(alias="from", min_length=2, max_length=80)
    to: list[str] = Field(default_factory=list, max_length=20)
    correlation_id: str | None = Field(default=None, max_length=80)
    causation_id: str | None = Field(default=None, max_length=80)
    created_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    priority: Priority = "normal"
    payload: dict[str, Any] = Field(default_factory=dict)
    cost: Cost = Field(default_factory=Cost)
    policy_version: str = "unset"

    model_config = {"populate_by_name": True}

    @field_validator("type")
    @classmethod
    def _known_type(cls, v: str) -> str:
        if v not in MESSAGE_TYPES:
            raise ValueError(f"unknown message type: {v}")
        return v

    @model_validator(mode="after")
    def _evidence_rule(self) -> Envelope:
        if self.type in EVIDENCE_REQUIRED:
            raw = self.payload.get("evidence")
            if not raw:
                raise ValueError(f"{self.type} requires payload.evidence (no claim without evidence)")
            for item in raw:
                Evidence.model_validate(item)
        return self

    def child(self, type: str, from_agent: str, payload: dict[str, Any], **kw: Any) -> Envelope:
        """Create a follow-up message that keeps the correlation chain intact."""
        return Envelope(
            type=type,
            from_agent=from_agent,
            correlation_id=kw.pop("correlation_id", None) or self.correlation_id or self.id,
            causation_id=self.id,
            payload=payload,
            **kw,
        )

    def to_wire(self) -> dict[str, Any]:
        return self.model_dump(mode="json", by_alias=True)
