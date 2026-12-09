"""Phase 3 tests: public catalogue, product detail, price alerts, affiliate click redirect and Concierge."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

os.environ["SAVESMI_ENV"] = "local"
os.environ["DEV_AUTH_BYPASS"] = "true"
os.environ.setdefault("DATABASE_URL", "postgresql://savesmi:savesmi@localhost:5432/savesmi")

from savesmi import agents, bus, guardian
from savesmi.api import create_app
from savesmi.config import get_settings
from savesmi.db import migrate, tx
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
            "TRUNCATE price_alerts, affiliate_clicks, concierge_logs, campaigns, macro_snapshots, "
            "raw_captures, messages, tasks, spend_ledger, guardian_events, signals, "
            "price_points, listings, products, assessments, decisions, proposal_events, proposals "
            "RESTART IDENTITY CASCADE"
        )
        conn.execute(
            "UPDATE agent_registry SET status = 'active' WHERE agent_id IN ("
            "'agent.marketplace_scout','agent.catalog_builder','agent.approval',"
            "'agent.analyst','agent.marketing','agent.product_manager','agent.concierge','agent.chief_of_staff')"
        )
        guardian.set_setting(conn, "kill_switch", False, "test")


def test_public_storefront_alerts_affiliate_and_concierge():
    client = TestClient(create_app())

    # 1. Draft + approve a solar inverter so it becomes live on the public storefront.
    assert client.post("/api/runs/demo", json={"sample_index": 1}).status_code == 200
    pid = client.get("/api/proposals").json()[0]["id"]
    assert client.post(f"/api/proposals/{pid}/decision", json={"decision": "approve"}).status_code == 200

    # 2. Public home endpoint returns categories + live product (no auth header required!).
    home = client.get("/api/public/home").json()
    assert len(home["categories"]) == 7
    assert len(home["products"]) == 1
    prod_id = home["products"][0]["id"]

    # 3. Product detail returns merchant listings sorted lowest-first + Analyst forecast.
    detail = client.get(f"/api/public/products/{prod_id}").json()
    assert len(detail["listings"]) == 2
    assert detail["listings"][0]["price_ngn"] <= detail["listings"][1]["price_ngn"]
    assert detail["forecast"] is not None

    # 4. Price-drop alert requires NDPA consent and saves cleanly.
    bad_alert = client.post(
        "/api/public/alerts",
        json={"product_id": prod_id, "channel": "whatsapp", "contact": "+2348012345678",
              "target_price_ngn": 580000, "ndpa_consent": False},
    )
    assert bad_alert.status_code == 400
    ok_alert = client.post(
        "/api/public/alerts",
        json={"product_id": prod_id, "channel": "whatsapp", "contact": "+2348012345678",
              "target_price_ngn": 580000, "ndpa_consent": True},
    )
    assert ok_alert.status_code == 200

    # 5. Affiliate click redirect logs the click and returns 302 to the merchant URL.
    listing_id = detail["listings"][0]["id"]
    redir = client.get(f"/api/public/out/{listing_id}", follow_redirects=False)
    assert redir.status_code == 302
    assert "kara.com.ng" in redir.headers["location"]

    with tx() as conn:
        clicks = conn.execute("SELECT COUNT(*) AS n FROM affiliate_clicks").fetchone()["n"]
        assert clicks == 1

    # 6. Ask Savesmi Concierge answers using only approved live products.
    con = client.post("/api/public/concierge", json={"question": "Best 5kVA solar inverter in Nigeria?"})
    assert con.status_code == 200
    body = con.json()
    assert len(body["answer"]) > 10
    assert any(p["id"] == prod_id for p in body["recommended"])
