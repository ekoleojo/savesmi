"""Telegram quick approvals + Morning/Evening Brief digests (allow-listed reviewers only)."""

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


def format_proposal_card(
    proposal: dict,
    assessment: dict | None = None,
    forecast: dict | None = None,
) -> tuple[str, dict]:
    p = proposal.get("payload") or {}
    rec = (assessment or {}).get("result") or {}
    fc = (forecast or {}).get("result") or {}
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
    if fc:
        verdict = str(fc.get("verdict", "neutral")).replace("_", " ").upper()
        lines.append(f"Analyst: *{fc.get('opportunity_score', '?')}/100* · Verdict: *{verdict}*")
        if fc.get("verdict_summary"):
            lines.append(f"  {fc['verdict_summary']}")

    keyboard = {
        "inline_keyboard": [[
            {"text": "✅ Approve", "callback_data": f"dec:{proposal['id']}:approve"},
            {"text": "✏️ Changes", "callback_data": f"dec:{proposal['id']}:changes"},
            {"text": "❌ Reject", "callback_data": f"dec:{proposal['id']}:reject"},
        ]]
    }
    return "\n".join(lines), keyboard


def build_digest(conn: psycopg.Connection, top_n: int = 5) -> dict[str, Any]:
    """Build the 07:00 / 18:00 WAT Morning Brief text and top proposal approval cards."""
    pending_rows = conn.execute(
        "SELECT * FROM proposals WHERE state = 'awaiting_founder' ORDER BY updated_at DESC LIMIT %s",
        (top_n,),
    ).fetchall()
    total_pending = conn.execute(
        "SELECT COUNT(*) AS n FROM proposals WHERE state = 'awaiting_founder'"
    ).fetchone()["n"]
    spent = guardian.spend_today(conn)
    cap = float(guardian.get_setting(conn, "global_daily_budget_usd"))
    ks = bool(guardian.get_setting(conn, "kill_switch"))
    drops = conn.execute(
        "SELECT COUNT(*) AS n FROM signals WHERE kind = 'price_drop' "
        "AND created_at > now() - interval '24 hours'"
    ).fetchone()["n"]

    header = (
        f"*Savesmi Brief*\n"
        f"• Awaiting decision: *{total_pending}*\n"
        f"• Price drops (24h): *{drops}*\n"
        f"• Spend today: `${spent:.2f}` / `${cap:.2f}` · Kill switch: {'ON' if ks else 'OFF'}"
    )

    cards: list[dict[str, Any]] = []
    for prop in pending_rows:
        assessment = conn.execute(
            "SELECT result, confidence FROM assessments WHERE proposal_id = %s AND kind = 'approval' "
            "ORDER BY created_at DESC LIMIT 1",
            (prop["id"],),
        ).fetchone()
        forecast = conn.execute(
            "SELECT result, confidence FROM assessments WHERE proposal_id = %s AND kind = 'forecast' "
            "ORDER BY created_at DESC LIMIT 1",
            (prop["id"],),
        ).fetchone()
        text, kb = format_proposal_card(prop, assessment, forecast)
        cards.append({"proposal_id": prop["id"], "text": text, "reply_markup": kb})

    return {"header": header, "total_pending": total_pending, "cards": cards}


def send_digest(conn: psycopg.Connection) -> dict[str, Any]:
    """Send the Morning/Evening Brief to every active reviewer with a Telegram ID."""
    digest = build_digest(conn)
    recipients = conn.execute(
        "SELECT email, telegram_user_id FROM reviewers WHERE active = true AND telegram_user_id IS NOT NULL"
    ).fetchall()
    sent = 0
    if get_settings().telegram_bot_token:
        for r in recipients:
            if send_message(int(r["telegram_user_id"]), digest["header"]):
                sent += 1
                for card in digest["cards"]:
                    send_message(int(r["telegram_user_id"]), card["text"], card["reply_markup"])
    return {
        "recipients": len(recipients),
        "sent": sent,
        "token_configured": bool(get_settings().telegram_bot_token),
        "header": digest["header"],
        "card_count": len(digest["cards"]),
    }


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
        if text.startswith(("/status", "/brief")):
            digest = build_digest(conn)
            return {"ok": True, "reply": digest["header"]}
        return {"ok": True, "reply": "Commands: /status, /brief"}

    return {"ok": True, "reply": "ignored"}


def answer_callback(callback_query_id: str, text: str) -> bool:
    token = get_settings().telegram_bot_token
    if not token:
        return False
    resp = httpx.post(
        f"https://api.telegram.org/bot{token}/answerCallbackQuery",
        json={"callback_query_id": callback_query_id, "text": text[:180]},
        timeout=10,
    )
    return resp.status_code == 200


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


def reply_to_update(update: dict[str, Any], result: dict[str, Any]) -> None:
    """Send live confirmation back to Telegram after handling a webhook update."""
    reply = result.get("reply")
    if not reply or reply == "ignored":
        return
    cb = update.get("callback_query")
    if cb:
        if cb.get("id"):
            answer_callback(str(cb["id"]), reply)
        chat_id = (cb.get("message") or {}).get("chat", {}).get("id") or cb.get("from", {}).get("id")
        if chat_id:
            send_message(int(chat_id), reply)
        return
    msg = update.get("message")
    if msg:
        chat_id = (msg.get("chat") or {}).get("id")
        if chat_id:
            send_message(int(chat_id), reply)
