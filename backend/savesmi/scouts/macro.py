"""Macro & FX Scout: tracks daily USD/NGN rate and emits an alert if Naira moves > 2%."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx
import psycopg
from psycopg.types.json import Jsonb

from .. import bus, guardian
from ..envelope import Envelope, new_id

log = logging.getLogger("savesmi.scouts.macro")

FX_API_URL = "https://open.er-api.com/v6/latest/USD"
ALERT_MOVE_PCT = 2.0


def latest_macro(conn: psycopg.Connection) -> dict[str, Any] | None:
    return conn.execute(
        "SELECT * FROM macro_snapshots ORDER BY day DESC LIMIT 1"
    ).fetchone()


def run_macro_scout(
    conn: psycopg.Connection,
    *,
    client: httpx.Client | None = None,
    rate_override: float | None = None,
) -> dict[str, Any]:
    """Fetch USD/NGN rate, record daily snapshot, and emit signal.detected if 7d move > 2%."""
    guardian.check_agent_can_act(conn, "agent.macro_scout")

    if rate_override is not None:
        rate = round(float(rate_override), 2)
        source_url = "https://savesmi.com/macro/override"
    else:
        own = client is None
        http = client or httpx.Client(timeout=12)
        try:
            resp = http.get(FX_API_URL)
            resp.raise_for_status()
            data = resp.json()
            ngn = (data.get("rates") or {}).get("NGN")
            if not ngn:
                raise ValueError("NGN rate missing from FX feed")
            rate = round(float(ngn), 2)
            source_url = FX_API_URL
        except Exception as exc:
            conn.execute(
                "UPDATE agent_registry SET last_error = %s, updated_at = now() WHERE agent_id = 'agent.macro_scout'",
                (str(exc)[:300],),
            )
            return {"ok": False, "error": str(exc)}
        finally:
            if own:
                http.close()

    # Compare against snapshot ~7 days ago (or oldest available prior snapshot).
    prev_row = conn.execute(
        "SELECT usd_ngn_official, day FROM macro_snapshots "
        "WHERE day < (now() AT TIME ZONE 'Africa/Lagos')::date "
        "ORDER BY ABS(day - ((now() AT TIME ZONE 'Africa/Lagos')::date - 7)) ASC LIMIT 1"
    ).fetchone()

    pct_7d = 0.0
    if prev_row and float(prev_row["usd_ngn_official"]) > 0:
        prev_rate = float(prev_row["usd_ngn_official"])
        pct_7d = round(((rate - prev_rate) / prev_rate) * 100.0, 2)

    now_iso = datetime.now(timezone.utc).isoformat()
    today = datetime.now(timezone.utc).date()
    evidence = [{"source": source_url, "captured_at": now_iso, "note": f"USD/NGN ₦{rate:,.2f} (7d {pct_7d:+.2f}%)"}]
    note = (
        f"Naira weakened {pct_7d:+.2f}% — imported electronics & solar likely to reprice up in 7–14 days."
        if pct_7d >= ALERT_MOVE_PCT
        else f"Naira strengthened {pct_7d:+.2f}% — import prices may ease."
        if pct_7d <= -ALERT_MOVE_PCT
        else "FX relatively stable over the past week."
    )

    snap_id = new_id("fx")
    conn.execute(
        """
        INSERT INTO macro_snapshots (id, day, usd_ngn_official, pct_change_7d, notes, evidence)
        VALUES (%s, %s, %s, %s, %s, %s)
        ON CONFLICT (day) DO UPDATE SET
            usd_ngn_official = EXCLUDED.usd_ngn_official,
            pct_change_7d = EXCLUDED.pct_change_7d,
            notes = EXCLUDED.notes,
            evidence = EXCLUDED.evidence,
            captured_at = now()
        """,
        (snap_id, today, rate, pct_7d, note, Jsonb(evidence)),
    )

    alerted = False
    if abs(pct_7d) >= ALERT_MOVE_PCT:
        alerted = True
        sig_id = new_id("sig")
        bus.publish(
            conn,
            Envelope(
                type="signal.detected",
                **{"from": "agent.macro_scout"},
                to=["agent.chief_of_staff"],
                correlation_id=sig_id,
                priority="high",
                payload={
                    "kind": "fx",
                    "title": f"USD/NGN moved {pct_7d:+.2f}% to ₦{rate:,.2f}",
                    "usd_ngn": rate,
                    "pct_change_7d": pct_7d,
                    "note": note,
                    "evidence": evidence,
                },
            ),
        )
        conn.execute(
            """
            INSERT INTO signals (
                id, kind, entity_key, title, category_hint, strength,
                region, data, evidence, detected_by
            ) VALUES (%s, 'fx', %s, %s, 'macro', %s, 'Nigeria', %s, %s, 'agent.macro_scout')
            """,
            (
                sig_id, f"usd-ngn-{today.isoformat()}",
                f"USD/NGN {pct_7d:+.2f}% (₦{rate:,.2f})",
                min(99, round(abs(pct_7d) * 15, 1)),
                Jsonb({"usd_ngn": rate, "pct_change_7d": pct_7d, "note": note}),
                Jsonb(evidence),
            ),
        )

    conn.execute(
        "UPDATE agent_registry SET last_run_at = now(), last_error = NULL, updated_at = now() "
        "WHERE agent_id = 'agent.macro_scout'"
    )
    return {"ok": True, "usd_ngn": rate, "pct_change_7d": pct_7d, "alerted": alerted, "note": note}
