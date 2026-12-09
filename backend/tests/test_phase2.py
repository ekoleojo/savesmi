"""Phase 2 tests: Macro & FX Scout, Analyst Agent forecast, Marketing Agent campaign drafts, Trend Radar API."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

os.environ["SAVESMI_ENV"] = "local"
os.environ["DEV_AUTH_BYPASS"] = "true"
os.environ.setdefault("DATABASE_URL", "postgresql://savesmi:savesmi@localhost:5432/savesmi")

from savesmi import agents, bus, guardian
from savesmi.api import create_app
from savesmi.config import get_settings
from savesmi.db import migrate, tx
from savesmi.scouts.macro import run_macro_scout
from savesmi.seed import seed


@pytest.fixture(scope="session", autouse=True)
def _setup():
    get_settings.cache_clear()
    migrate()
    seed()
    agents.register_all()


@pytest.fixture(autouse=True)
def _clean():
    with tx() as conn:
        conn.execute(
            "TRUNCATE campaigns, macro_snapshots, raw_captures, messages, tasks, spend_ledger, "
            "guardian_events, signals, price_points, listings, products, assessments, decisions, "
            "proposal_events, proposals RESTART IDENTITY CASCADE"
        )
        conn.execute(
            "UPDATE agent_registry SET status = 'active' WHERE agent_id IN ("
            "'agent.marketplace_scout','agent.macro_scout','agent.catalog_builder',"
            "'agent.approval','agent.analyst','agent.marketing','agent.product_manager','agent.chief_of_staff')"
        )
        guardian.set_setting(conn, "kill_switch", False, "test")


def test_macro_fx_alert_and_analyst_buy_now_verdict():
    # Insert a 7-day-old baseline of ₦1,550/USD, then record today's move to ₦1,620 (+4.52% > 2%).
    with tx() as conn:
        week_ago = (datetime.now(timezone.utc) - timedelta(days=7)).date()
        conn.execute(
            "INSERT INTO macro_snapshots (id, day, usd_ngn_official, pct_change_7d) "
            "VALUES ('fx_old', %s, 1550.00, 0)",
            (week_ago,),
        )
        res = run_macro_scout(conn, rate_override=1620.0)
        assert res["ok"] is True
        assert res["alerted"] is True
        assert res["pct_change_7d"] > 2.0

        # Emit a solar inverter proposal -> Catalog Builder -> Approval -> Analyst automatically!
        agents.run_demo_round_trip(conn, index=1)

    assert bus.drain_local() >= 4

    client = TestClient(create_app())
    props = client.get("/api/proposals").json()
    assert len(props) == 1
    prop = props[0]
    kinds = {a["kind"] for a in prop["assessments"]}
    assert "approval" in kinds
    assert "forecast" in kinds
    fc = next(a["result"] for a in prop["assessments"] if a["kind"] == "forecast")
    assert fc["verdict"] == "buy_now"
    assert fc["opportunity_score"] >= 70
    assert fc["fx_sensitivity"] == "high"

    # Founder approves -> Product Manager publishes -> Marketing Agent drafts a campaign!
    dec = client.post(f"/api/proposals/{prop['id']}/decision", json={"decision": "approve"})
    assert dec.status_code == 200
    assert dec.json()["state"] == "managed"

    campaigns = client.get("/api/campaigns").json()
    assert len(campaigns) == 1
    cmp = campaigns[0]
    assert cmp["status"] == "draft"
    assert cmp["budget_ngn"] == 0
    assert "whatsapp" in cmp["copy_drafts"]
    assert "tiktok_hook" in cmp["copy_drafts"]

    # Trend Radar endpoint returns macro snapshot + signals.
    trends = client.get("/api/trends").json()
    assert trends["macro"] is not None
    assert float(trends["macro"]["usd_ngn_official"]) == 1620.0
    assert len(trends["signals"]) >= 2
