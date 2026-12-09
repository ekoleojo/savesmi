"""Phase 1 tests: Marketplace Scout, Search Scout, Price Tracker, Telegram digest and Sources API."""

from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient

os.environ["SAVESMI_ENV"] = "local"
os.environ["DEV_AUTH_BYPASS"] = "true"
os.environ.setdefault("DATABASE_URL", "postgresql://savesmi:savesmi@localhost:5432/savesmi")

from savesmi import agents, bus, guardian, telegram
from savesmi.api import create_app
from savesmi.config import get_settings
from savesmi.db import migrate, tx
from savesmi.scouts.marketplace import extract_jsonld_products, scout_source
from savesmi.scouts.price_tracker import due_listings, record_price_check
from savesmi.scouts.search import classify_query, run_search_scout
from savesmi.seed import seed

SAMPLE_HTML = """<!doctype html><html><head>
<script type="application/ld+json">
{
  "@context": "https://schema.org",
  "@type": "ItemList",
  "itemListElement": [
    {
      "@type": "ListItem",
      "position": 1,
      "item": {
        "@type": "Product",
        "name": "Tecno Spark 30 Pro 256GB",
        "brand": {"@type": "Brand", "name": "Tecno"},
        "url": "https://slot.ng/tecno-spark-30-pro",
        "offers": {"@type": "Offer", "price": "265000", "priceCurrency": "NGN", "availability": "https://schema.org/InStock"}
      }
    }
  ]
}
</script></head><body>Slot Nigeria</body></html>"""

SAMPLE_TRENDS_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:ht="https://trends.google.com/trending/rss">
  <channel>
    <item>
      <title>Starlink Nigeria price</title>
      <link>https://trends.google.com/trending/rss?geo=NG#starlink</link>
      <ht:approx_traffic>20,000+</ht:approx_traffic>
    </item>
    <item>
      <title>Super Eagles match today</title>
      <link>https://trends.google.com/trending/rss?geo=NG#eagles</link>
      <ht:approx_traffic>50,000+</ht:approx_traffic>
    </item>
    <item>
      <title>Felicity 5kVA Solar Inverter</title>
      <link>https://trends.google.com/trending/rss?geo=NG#solar</link>
      <ht:approx_traffic>5,000+</ht:approx_traffic>
    </item>
  </channel>
</rss>"""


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
            "TRUNCATE raw_captures, messages, tasks, spend_ledger, guardian_events, signals, "
            "price_points, listings, products, assessments, decisions, proposal_events, proposals "
            "RESTART IDENTITY CASCADE"
        )
        conn.execute(
            "UPDATE agent_registry SET status = 'active' WHERE agent_id IN ("
            "'agent.marketplace_scout','agent.search_scout','agent.price_tracker',"
            "'agent.catalog_builder','agent.approval','agent.product_manager','agent.chief_of_staff')"
        )
        guardian.set_setting(conn, "kill_switch", False, "test")
        conn.execute("UPDATE sources SET allowed = false WHERE id = 'slot.ng'")


def test_jsonld_extraction_and_hash_deduplication():
    items = extract_jsonld_products(SAMPLE_HTML, "https://slot.ng/phones", "Slot Systems")
    assert len(items) == 1
    assert items[0]["title"] == "Tecno Spark 30 Pro 256GB"
    assert items[0]["price_ngn"] == 265000

    # Mock HTTP transport so tests never hit external sites.
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/robots.txt":
            return httpx.Response(200, text="User-agent: *\nAllow: /\n")
        return httpx.Response(200, text=SAMPLE_HTML)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport) as http:
        # 1. Refused while slot.ng is NOT allow-listed.
        with tx() as conn:
            blocked = scout_source(conn, "slot.ng", client=http)
            assert blocked["skipped"] == "not_allowed"

        # 2. Allow-list slot.ng -> first crawl emits 1 signal.
        with tx() as conn:
            conn.execute(
                "UPDATE sources SET allowed = true, crawl_policy = "
                "'{\"respect_robots\": true, \"max_pages_per_day\": 10, \"delay_seconds\": 0, "
                "\"seed_urls\": [{\"url\": \"https://slot.ng/phones\", \"category_slug\": \"phones\"}]}'::jsonb "
                "WHERE id = 'slot.ng'"
            )
            first = scout_source(conn, "slot.ng", client=http)
            assert first["signals"] == 1
            assert first["pages_unchanged"] == 0

        # 3. Second crawl with identical HTML -> skipped via SHA-256 hash, zero signals!
        with tx() as conn:
            second = scout_source(conn, "slot.ng", client=http)
            assert second["signals"] == 0
            assert second["pages_unchanged"] == 1

    # Drain bus -> Catalog Builder + Approval Agent queue Tecno Spark 30 Pro for founder.
    assert bus.drain_local() >= 2
    with tx() as conn:
        prop = conn.execute("SELECT * FROM proposals WHERE title = 'Tecno Spark 30 Pro 256GB'").fetchone()
        assert prop is not None
        assert prop["state"] == "awaiting_founder"


def test_search_scout_filters_nigerian_trends():
    assert classify_query("Starlink Nigeria price") == "internet-data"
    assert classify_query("Super Eagles match today") is None
    assert classify_query("Felicity 5kVA Solar Inverter") == "solar-inverters"

    with tx() as conn:
        res = run_search_scout(conn, xml_override=SAMPLE_TRENDS_RSS)
    assert res["ok"] is True
    assert res["checked"] == 3
    assert res["signals"] == 2
    assert bus.drain_local() >= 4


def test_price_tracker_tiered_due_and_drop_alert():
    with tx() as conn:
        conn.execute(
            "INSERT INTO products (id, entity_key, canonical_name, category_slug, status, demo) "
            "VALUES ('prd_1', 'itel-a80', 'Itel A80 128GB', 'phones', 'live', false)"
        )
        old_time = datetime.now(timezone.utc) - timedelta(hours=25)
        conn.execute(
            "INSERT INTO listings (id, product_id, merchant, url, tier, last_seen) "
            "VALUES ('lst_1', 'prd_1', 'Slot Systems', 'https://slot.ng/itel-a80', 'hot', %s)",
            (old_time,),
        )
        conn.execute(
            "INSERT INTO price_points (listing_id, day, price_ngn) "
            "VALUES ('lst_1', (now() AT TIME ZONE 'Africa/Lagos')::date - 1, 150000)"
        )
        due = due_listings(conn)
        assert len(due) == 1
        # Price drops 13.3% (150k -> 130k) -> triggers price_drop signal.
        res = record_price_check(conn, due[0], 130000)
        assert res["dropped"] is True
        drops = conn.execute("SELECT * FROM signals WHERE kind = 'price_drop'").fetchall()
        assert len(drops) == 1


def test_sources_and_telegram_digest_endpoints():
    client = TestClient(create_app())
    r = client.patch("/api/sources/slot.ng", json={"allowed": True})
    assert r.status_code == 200
    assert r.json()["allowed"] is True

    # Seed one demo proposal and check digest output.
    assert client.post("/api/runs/demo", json={"sample_index": 0}).status_code == 200
    dig = client.post("/api/telegram/digest")
    assert dig.status_code == 200
    body = dig.json()
    assert body["card_count"] == 1
    assert "Awaiting decision" in body["header"]
