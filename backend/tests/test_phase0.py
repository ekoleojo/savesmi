"""Phase 0 end-to-end tests: envelope, Guardian, proposal lifecycle, reviewers, API & Telegram."""

from __future__ import annotations

import os
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

os.environ["SAVESMI_ENV"] = "local"
os.environ["DEV_AUTH_BYPASS"] = "true"
os.environ.setdefault("DATABASE_URL", "postgresql://savesmi:savesmi@localhost:5432/savesmi")

from savesmi import agents, bus, guardian
from savesmi.api import create_app
from savesmi.config import get_settings
from savesmi.db import migrate, tx
from savesmi.envelope import Envelope
from savesmi.seed import seed


@pytest.fixture(scope="session", autouse=True)
def _setup_db():
    get_settings.cache_clear()
    migrate()
    seed()
    agents.register_all()


@pytest.fixture(autouse=True)
def _clean_state():
    with tx() as conn:
        conn.execute(
            "TRUNCATE messages, tasks, spend_ledger, guardian_events, signals, "
            "price_points, listings, products, assessments, decisions, proposal_events, proposals "
            "RESTART IDENTITY CASCADE"
        )
        conn.execute("UPDATE agent_registry SET status = 'active' WHERE agent_id IN ("
                     "'agent.chief_of_staff','agent.guardian','agent.marketplace_scout',"
                     "'agent.catalog_builder','agent.approval','agent.product_manager')")
        guardian.set_setting(conn, "kill_switch", False, "test")
        guardian.set_setting(conn, "global_daily_budget_usd", 1.50, "test")
        conn.execute("DELETE FROM reviewers WHERE email <> %s", (get_settings().owner_email.lower(),))


def test_envelope_requires_evidence():
    with pytest.raises(ValueError, match="no claim without evidence"):
        Envelope(type="signal.detected", **{"from": "agent.marketplace_scout"}, payload={"title": "Phone"})

    env = Envelope(
        type="signal.detected",
        **{"from": "agent.marketplace_scout"},
        payload={
            "title": "Phone",
            "evidence": [{"source": "https://slot.ng/p/1", "captured_at": datetime.now(UTC).isoformat()}],
        },
    )
    assert env.id.startswith("msg_")


def test_full_agent_round_trip_and_publish():
    with tx() as conn:
        info = agents.run_demo_round_trip(conn, index=0)
    delivered = bus.drain_local()
    assert delivered >= 3  # signal.detected -> proposal.created -> proposal.recommendation

    with tx() as conn:
        prop = conn.execute("SELECT * FROM proposals WHERE entity_key = %s", (info["entity_key"],)).fetchone()
        assert prop is not None
        assert prop["state"] == "awaiting_founder"
        assessments = conn.execute(
            "SELECT * FROM assessments WHERE proposal_id = %s", (prop["id"],)
        ).fetchall()
        approval_assessments = [a for a in assessments if a["kind"] == "approval"]
        assert len(approval_assessments) == 1
        assert approval_assessments[0]["result"]["recommendation"] == "approve"

    # Founder approves via API -> Product Manager publishes it to live products.
    client = TestClient(create_app())
    r = client.post(f"/api/proposals/{prop['id']}/decision", json={"decision": "approve", "reason": "Looks solid"})
    assert r.status_code == 200
    assert r.json()["state"] == "managed"

    with tx() as conn:
        prod = conn.execute("SELECT * FROM products WHERE proposal_id = %s", (prop["id"],)).fetchone()
        assert prod is not None
        assert prod["status"] == "live"
        listings = conn.execute("SELECT * FROM listings WHERE product_id = %s", (prod["id"],)).fetchall()
        assert len(listings) == 3


def test_guardian_kill_switch_blocks_agents():
    client = TestClient(create_app())
    assert client.post("/api/guardian/kill-switch", json={"enabled": True, "reason": "drill"}).status_code == 200
    r = client.post("/api/runs/demo", json={"sample_index": 1})
    assert r.status_code == 423  # Locked by Guardian


def test_guardian_budget_cap_blocks_ai_call():
    with tx() as conn:
        guardian.record_spend(conn, "agent.catalog_builder", 1.49, tokens=1000, model="gemini-4-hydrogen")
        with pytest.raises(guardian.GuardianBlock) as exc:
            guardian.check_ai_call(conn, "agent.catalog_builder", 0.05)
        assert exc.value.rule == "budget.global_ceiling"


def test_reviewer_role_limits_and_telegram_approval():
    client = TestClient(create_app())
    # Invite a category reviewer scoped to phones with max_risk=50 and a Telegram ID.
    r = client.post(
        "/api/reviewers",
        json={
            "email": "cat@savesmi.com",
            "role": "category_reviewer",
            "categories": ["phones"],
            "max_risk": 50,
            "telegram_user_id": 99001122,
        },
    )
    assert r.status_code == 200

    # Create a solar-inverters proposal (outside cat@savesmi.com's category).
    assert client.post("/api/runs/demo", json={"sample_index": 1}).status_code == 200
    props = client.get("/api/proposals").json()
    solar_pid = props[0]["id"]

    # Category reviewer for phones is refused on solar-inverters.
    denied = client.post(
        f"/api/proposals/{solar_pid}/decision",
        headers={"x-dev-email": "cat@savesmi.com"},
        json={"decision": "approve"},
    )
    assert denied.status_code == 403

    # Create a phones proposal (risk 28 <= 50) -> Telegram approval by cat@savesmi.com succeeds.
    assert client.post("/api/runs/demo", json={"sample_index": 0}).status_code == 200
    phones_pid = [p for p in client.get("/api/proposals").json() if p["category_slug"] == "phones"][0]["id"]

    tg = client.post(
        "/api/webhooks/telegram",
        json={"callback_query": {"from": {"id": 99001122}, "data": f"dec:{phones_pid}:approve"}},
    )
    assert tg.status_code == 200
    assert tg.json()["ok"] is True

    # Verify Product Manager published it.
    detail = client.get(f"/api/proposals/{phones_pid}").json()
    assert detail["state"] == "managed"
    assert detail["decisions"][0]["channel"] == "telegram"
