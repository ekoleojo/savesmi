"""Telegram quick approvals: allow-listed reviewers only, inline buttons and digest formatting."""

from __future__ import annotations

from typing import Any

import httpx
import psycopg

from . import bus, guardian, ledger
from .config import get_settings
from .envelope import Envelope
from .ledger import Principal


def principal_from_telegram(conn: psycopg.Connection, telegram_user_id: int) -> Principal | None:
    row = conn.execute(
        "SELECT email, role, categories, max_risk, active FROM reviewers WHERE telegram_user_id = %s",
        (telegram_user_id,),
    ).fetchone()
    if not row or not row["active"]:
        return None
    return Principal(
        email=row["email"],
        role=row["role"],
        categories=tuple(row["categories"] or ()),
        max_risk=int(row["max_risk"]),
    )


def format_proposal_card(proposal: dict, assessment: dict | None = None) -> tuple[str, dict]:
    p = proposal.get("payload") or {}
    rec = (assessment or {}).get("result") or {}
    lines = [
        f"*{proposal['id']}* — {proposal['title']}",
        f"Category: `{proposal.get('category_slug') or '—'}` · Risk: {proposal['risk_score']}/100",
    ]
    pr = p.get("price_range_ngn")
    if pr and len(pr) == 2:
        lines.append(f"Price: ₦{int(pr[0]):,} – ₦{int(pr[1]):,}")
    if rec:
        lines.append(
            f"Approval Agent: *{rec.get('recommendation', '?').upper()}* "
            f"({int((rec.get('confidence') or 0) * 100)}%)"
        )
        for r in rec.get("reasons", [])[:2]:
            lines.append(f"  + {r}")
        for r in rec.get("risks", [])[:2]:
            lines.append(f"  ! {r}")

    keyboard = {
        "inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"dec:{proposal['id']}:approve"},
            {"text": "✏️ Changes", "callback_data": f"dec:{proposal['id']}:changes"},
            {"text": "❌ Reject", "callback_data": f"dec:{proposal['id']}:reject"},
        ]]
    }
    return "\n".join(lines), keyboard


def handle_update(conn: psycopg.Connection, update: dict[str, Any]) -> dict[str, Any]:
    """Process an incoming Telegram webhook update (callback button or /command)."""
    cb = update.get("callback_query")
    if cb:
        uid = cb.get("from", {}).get("id")
        principal = principal_from_telegram(conn, int(uid)) if uid else None
        if not principal:
            return {"ok": False, "reply": "Not authorised."}
        parts = (cb.get("data") or "").split(":")
        if len(parts) != 3 or parts[0] != "dec":
            return {"ok": False, "reply": "Unknown action."}
        _, pid, decision = parts
        try:
            new_state = ledger.record_decision(conn, pid, principal, decision, channel="telegram")
            bus.publish(
                conn,
                Envelope(
                    type="decision.made",
                    **{"from": "agent.chief_of_staff"},
                    to=["agent.product_manager"],
                    correlation_id=pid,
                    payload={"proposal_id": pid, "decision": decision, "decided_by": principal.email},
                ),
            )
            return {"ok": True, "proposal_id": pid, "state": new_state,
                    "reply": f"{pid} marked {new_state} by {principal.email}"}
        except (ledger.InvalidTransition, ledger.NotAuthorised) as exc:
            return {"ok": False, "reply": str(exc)}

    msg = update.get("message")
    if msg:
        uid = msg.get("from", {}).get("id")
        principal = principal_from_telegram(conn, int(uid)) if uid else None
        if not principal:
            return {"ok": False, "reply": "Not authorised."}
        text = (msg.get("text") or "").strip()
        if text.startswith("/status") or text.startswith("/brief"):
            pending = conn.execute(
                "SELECT COUNT(*) AS n FROM proposals WHERE state = 'awaiting_founder'"
            ).fetchone()["n"]
            spent = guardian.spend_today(conn)
            cap = float(guardian.get_setting(conn, "global_daily_budget_usd"))
            ks = "ON" if guardian.get_setting(conn, "kill_switch") else "OFF"
            return {
                "ok": True,
                "reply": f"Savesmi status: {pending} awaiting decision · Spend today ${spent:.2f}/${cap:.2f} · Kill switch {ks}",
            }
        return {"ok": True, "reply": "Commands: /status, /brief"}

    return {"ok": True, "reply": "ignored"}


def send_message(chat_id: int, text: str, reply_markup: dict | None = None) -> bool:
    """Send a Telegram message if TELEGRAM_BOT_TOKEN is configured; otherwise no-op."""
    token = get_settings().telegram_bot_token
    if not token:
        return False
    body: dict[str, Any] = {"chat_id": chat_id, "text": text, "parse_mode": "Markdown"}
    if reply_markup:
        body["reply_markup"] = reply_markup
    resp = httpx.post(f"https://api.telegram.org/bot{token}/sendMessage", json=body, timeout=10)
    return resp.status_code == 200
