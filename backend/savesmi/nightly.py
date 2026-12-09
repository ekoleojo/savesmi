"""Nightly Budget Mode orchestrator (02:00 - 07:00 WAT pipeline)."""

from __future__ import annotations

import logging
from typing import Any

from . import bus, guardian, telegram
from .db import tx
from .scouts.macro import run_macro_scout
from .scouts.marketplace import scout_source
from .scouts.price_tracker import run_price_tracker
from .scouts.search import run_search_scout

log = logging.getLogger("savesmi.nightly")


def run_nightly_pipeline(*, send_telegram: bool = True) -> dict[str, Any]:
    """Execute the Budget Mode batch: Macro/FX -> Scouts -> Price Tracker -> Drain Bus -> Morning Brief."""
    summary: dict[str, Any] = {
        "macro": None, "marketplace": [], "search": None,
        "price_tracker": None, "bus_delivered": 0, "digest": None,
    }

    with tx() as conn:
        if guardian.get_setting(conn, "kill_switch"):
            return {"skipped": "kill_switch_on"}

        # 0. Macro & FX snapshot first so Analyst has today's ₦/USD rate.
        try:
            summary["macro"] = run_macro_scout(conn)
        except guardian.GuardianBlock as exc:
            summary["macro"] = {"blocked": str(exc)}

        # 1. Allow-listed marketplace sources (excluding demo).
        sources = conn.execute(
            "SELECT id FROM sources WHERE allowed = true AND kind <> 'demo' ORDER BY id"
        ).fetchall()
        for s in sources:
            try:
                summary["marketplace"].append(scout_source(conn, s["id"]))
            except guardian.GuardianBlock as exc:
                summary["marketplace"].append({"source_id": s["id"], "blocked": str(exc)})
                break

        # 2. Search & Demand Scout (Google Trends Nigeria RSS).
        try:
            summary["search"] = run_search_scout(conn)
        except guardian.GuardianBlock as exc:
            summary["search"] = {"blocked": str(exc)}

        # 3. Tiered Price Tracker (hot daily, warm 3d, cold 7d).
        try:
            summary["price_tracker"] = run_price_tracker(conn)
        except guardian.GuardianBlock as exc:
            summary["price_tracker"] = {"blocked": str(exc)}

    # 4. Drain outbox -> Catalog Builder -> Approval Agent -> Mission Control.
    summary["bus_delivered"] = bus.drain_local(max_messages=100)

    # 5. Morning Brief / Telegram digest.
    if send_telegram:
        with tx() as conn:
            summary["digest"] = telegram.send_digest(conn)

    return summary
