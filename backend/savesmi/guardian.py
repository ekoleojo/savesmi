"""Guardian: the internal auditor. Kill switch, pauses, daily caps and spend tracking.

The Guardian is deliberately rule-based (no AI) so it is cheap, predictable and can't be
talked out of its rules by scraped content.
"""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from .envelope import Envelope

DEFAULT_SETTINGS: dict[str, Any] = {
    "kill_switch": False,
    "global_daily_budget_usd": 1.50,
    "max_proposals_per_day": 25,
    "max_ai_calls_per_day": 150,
    "max_pages_per_source_per_day": 300,
    "warn_at_fraction": 0.8,
}

TODAY_SQL = "(now() AT TIME ZONE 'Africa/Lagos')::date"


class GuardianBlock(Exception):
    def __init__(self, rule: str, detail: str):
        super().__init__(f"[{rule}] {detail}")
        self.rule = rule
        self.detail = detail


def get_setting(conn: psycopg.Connection, key: str) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key = %s", (key,)).fetchone()
    return row["value"] if row else DEFAULT_SETTINGS.get(key)


def set_setting(conn: psycopg.Connection, key: str, value: Any, actor: str) -> None:
    conn.execute(
        """
        INSERT INTO settings (key, value, updated_by) VALUES (%s, %s, %s)
        ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_by = EXCLUDED.updated_by,
                                        updated_at = now()
        """,
        (key, Jsonb(value), actor),
    )


def alert(
    conn: psycopg.Connection,
    severity: str,
    rule: str,
    detail: str,
    agent_id: str | None = None,
    message_id: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO guardian_events (severity, agent_id, rule, detail, message_id) VALUES (%s, %s, %s, %s, %s)",
        (severity, agent_id, rule, detail, message_id),
    )


def spend_today(conn: psycopg.Connection, agent_id: str | None = None) -> float:
    if agent_id:
        row = conn.execute(
            f"SELECT COALESCE(SUM(usd), 0) AS s FROM spend_ledger WHERE day = {TODAY_SQL} AND agent_id = %s",
            (agent_id,),
        ).fetchone()
    else:
        row = conn.execute(
            f"SELECT COALESCE(SUM(usd), 0) AS s FROM spend_ledger WHERE day = {TODAY_SQL}"
        ).fetchone()
    return float(row["s"])


def ai_calls_today(conn: psycopg.Connection) -> int:
    row = conn.execute(
        f"SELECT COUNT(*) AS n FROM spend_ledger WHERE day = {TODAY_SQL} AND model IS NOT NULL"
    ).fetchone()
    return int(row["n"])


def proposals_today(conn: psycopg.Connection) -> int:
    row = conn.execute(
        f"SELECT COUNT(*) AS n FROM proposals WHERE (created_at AT TIME ZONE 'Africa/Lagos')::date = {TODAY_SQL}"
    ).fetchone()
    return int(row["n"])


def record_spend(
    conn: psycopg.Connection,
    agent_id: str,
    usd: float,
    *,
    tokens: int = 0,
    model: str | None = None,
    message_id: str | None = None,
    note: str | None = None,
) -> None:
    conn.execute(
        "INSERT INTO spend_ledger (agent_id, model, tokens, usd, message_id, note) VALUES (%s, %s, %s, %s, %s, %s)",
        (agent_id, model, tokens, usd, message_id, note),
    )
    ceiling = float(get_setting(conn, "global_daily_budget_usd"))
    total = spend_today(conn)
    if ceiling > 0 and total >= ceiling * float(get_setting(conn, "warn_at_fraction")):
        alert(conn, "warning", "budget.near_ceiling",
              f"Spend today ${total:.4f} of ${ceiling:.2f} ceiling", agent_id)


def check_agent_can_act(conn: psycopg.Connection, agent_id: str) -> dict:
    """Raise GuardianBlock if the agent must not act right now. Returns the agent row."""
    if get_setting(conn, "kill_switch"):
        raise GuardianBlock("kill_switch", "Global kill switch is ON")
    agent = conn.execute("SELECT * FROM agent_registry WHERE agent_id = %s", (agent_id,)).fetchone()
    if agent is None:
        raise GuardianBlock("unknown_agent", f"{agent_id} is not registered")
    if agent["status"] != "active":
        raise GuardianBlock("agent_not_active", f"{agent_id} is {agent['status']}")
    return agent


def check_budget(conn: psycopg.Connection, agent_id: str, estimated_usd: float = 0.0) -> None:
    ceiling = float(get_setting(conn, "global_daily_budget_usd"))
    if ceiling > 0 and spend_today(conn) + estimated_usd > ceiling:
        raise GuardianBlock("budget.global_ceiling", f"Daily ceiling ${ceiling:.2f} reached")
    agent = conn.execute(
        "SELECT budget_daily_usd FROM agent_registry WHERE agent_id = %s", (agent_id,)
    ).fetchone()
    agent_cap = float(agent["budget_daily_usd"]) if agent else 0.0
    if agent_cap > 0 and spend_today(conn, agent_id) + estimated_usd > agent_cap:
        raise GuardianBlock("budget.agent_cap", f"{agent_id} daily cap ${agent_cap:.2f} reached")


def check_ai_call(conn: psycopg.Connection, agent_id: str, estimated_usd: float) -> None:
    check_agent_can_act(conn, agent_id)
    check_budget(conn, agent_id, estimated_usd)
    cap = int(get_setting(conn, "max_ai_calls_per_day"))
    if ai_calls_today(conn) >= cap:
        raise GuardianBlock("cap.ai_calls", f"Max {cap} AI calls/day reached")


def check_publish(conn: psycopg.Connection, env: Envelope) -> None:
    """Every outgoing message passes through here before it is written to the log."""
    check_agent_can_act(conn, env.from_agent)
    if env.type == "proposal.created":
        cap = int(get_setting(conn, "max_proposals_per_day"))
        # The proposal row is inserted before the message, so > cap means over the limit.
        if proposals_today(conn) > cap:
            raise GuardianBlock("cap.proposals", f"Max {cap} new proposals/day reached; rolls to next night")
