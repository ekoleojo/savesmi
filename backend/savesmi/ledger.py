"""Work ledger: proposal lifecycle state machine, assessments and decisions."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

# Allowed transitions (blueprint section 3.2). Anything else is a bug and is refused.
TRANSITIONS: dict[str, frozenset[str]] = {
    "detected": frozenset({"drafted"}),
    "drafted": frozenset({"under_review"}),
    "under_review": frozenset({"revise", "assessed", "auto_rejected"}),
    "revise": frozenset({"drafted"}),
    "assessed": frozenset({"awaiting_founder"}),
    "awaiting_founder": frozenset({"approved", "changes_requested", "rejected"}),
    "changes_requested": frozenset({"drafted"}),
    "approved": frozenset({"published"}),
    "published": frozenset({"managed"}),
    "managed": frozenset({"retired"}),
}
TERMINAL = frozenset({"rejected", "auto_rejected", "retired"})
OPEN_STATES = ("detected", "drafted", "under_review", "revise", "assessed", "awaiting_founder",
               "changes_requested", "approved")

DECISION_TO_STATE = {"approve": "approved", "reject": "rejected", "changes": "changes_requested"}


class InvalidTransition(Exception):
    pass


class NotAuthorised(Exception):
    pass


def create_proposal(
    conn: psycopg.Connection,
    *,
    type: str,
    title: str,
    created_by: str,
    entity_key: str | None = None,
    category_slug: str | None = None,
    payload: dict[str, Any] | None = None,
    risk_score: int = 50,
    demo: bool = False,
) -> str:
    row = conn.execute(
        """
        INSERT INTO proposals (type, title, entity_key, category_slug, payload, risk_score, created_by, demo)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
        """,
        (type, title, entity_key, category_slug, Jsonb(payload or {}), risk_score, created_by, demo),
    ).fetchone()
    pid = row["id"]
    conn.execute(
        "INSERT INTO proposal_events (proposal_id, from_state, to_state, actor, note) VALUES (%s, NULL, %s, %s, %s)",
        (pid, "detected", created_by, "created"),
    )
    return pid


def find_open_proposal(conn: psycopg.Connection, type: str, entity_key: str) -> dict | None:
    return conn.execute(
        "SELECT * FROM proposals WHERE type = %s AND entity_key = %s AND state = ANY(%s) FOR UPDATE",
        (type, entity_key, list(OPEN_STATES)),
    ).fetchone()


def transition(
    conn: psycopg.Connection, proposal_id: str, to_state: str, actor: str, note: str | None = None
) -> str:
    row = conn.execute("SELECT state FROM proposals WHERE id = %s FOR UPDATE", (proposal_id,)).fetchone()
    if row is None:
        raise InvalidTransition(f"{proposal_id} not found")
    current = row["state"]
    if to_state not in TRANSITIONS.get(current, frozenset()):
        raise InvalidTransition(f"{proposal_id}: {current} -> {to_state} is not allowed")
    conn.execute("UPDATE proposals SET state = %s, updated_at = now() WHERE id = %s", (to_state, proposal_id))
    conn.execute(
        "INSERT INTO proposal_events (proposal_id, from_state, to_state, actor, note) VALUES (%s, %s, %s, %s, %s)",
        (proposal_id, current, to_state, actor, note),
    )
    return current


def add_note(conn: psycopg.Connection, proposal_id: str, actor: str, note: str) -> None:
    state = conn.execute("SELECT state FROM proposals WHERE id = %s", (proposal_id,)).fetchone()["state"]
    conn.execute(
        "INSERT INTO proposal_events (proposal_id, from_state, to_state, actor, note) VALUES (%s, %s, %s, %s, %s)",
        (proposal_id, state, state, actor, note),
    )


def add_assessment(
    conn: psycopg.Connection,
    proposal_id: str,
    agent_id: str,
    kind: str,
    result: dict[str, Any],
    confidence: float | None,
    cost_usd: float = 0.0,
) -> None:
    conn.execute(
        """
        INSERT INTO assessments (proposal_id, agent_id, kind, result, confidence, cost_usd)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (proposal_id, agent_id, kind, Jsonb(result), confidence, cost_usd),
    )


@dataclass(frozen=True)
class Principal:
    email: str
    role: str  # owner | category_reviewer | marketing_reviewer | observer | scheduler
    categories: tuple[str, ...] = ()
    max_risk: int = 0


def can_decide(principal: Principal, proposal: dict) -> bool:
    """Reviewer limits from blueprint section 11.1."""
    if principal.role == "owner":
        return True
    if principal.role == "category_reviewer":
        return (
            proposal["type"] in ("new_product", "update")
            and proposal.get("category_slug") in principal.categories
            and proposal["risk_score"] <= principal.max_risk
        )
    if principal.role == "marketing_reviewer":
        budget = (proposal.get("payload") or {}).get("budget_ngn") or 0
        return proposal["type"] == "campaign" and budget == 0
    return False


def record_decision(
    conn: psycopg.Connection,
    proposal_id: str,
    principal: Principal,
    decision: str,
    *,
    channel: str = "web",
    reason: str | None = None,
    edits: dict[str, Any] | None = None,
) -> str:
    if decision not in DECISION_TO_STATE:
        raise ValueError(f"unknown decision {decision}")
    proposal = conn.execute("SELECT * FROM proposals WHERE id = %s FOR UPDATE", (proposal_id,)).fetchone()
    if proposal is None:
        raise InvalidTransition(f"{proposal_id} not found")
    if not can_decide(principal, proposal):
        raise NotAuthorised(f"{principal.email} ({principal.role}) may not decide {proposal_id}")
    to_state = DECISION_TO_STATE[decision]
    transition(conn, proposal_id, to_state, principal.email, reason)
    conn.execute(
        """
        INSERT INTO decisions (proposal_id, decided_by, channel, decision, edits, reason)
        VALUES (%s, %s, %s, %s, %s, %s)
        """,
        (proposal_id, principal.email, channel, decision, Jsonb(edits or {}), reason),
    )
    if edits:
        conn.execute(
            "UPDATE proposals SET payload = payload || %s, updated_at = now() WHERE id = %s",
            (Jsonb(edits), proposal_id),
        )
    return to_state
