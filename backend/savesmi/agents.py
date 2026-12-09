"""Phase 0 agents: a full round-trip from signal -> draft -> approval review -> founder -> publish.

These run with zero LLM cost in Phase 0 (deterministic rules) so the entire organisation,
bus, ledger, Guardian and Mission Control can be exercised before turning on live crawlers
and Gemini extraction in Phase 1.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from . import bus, ledger
from .envelope import Envelope, new_id


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:64]


# ---------------------------------------------------------------------------
# 1. Catalog Builder: turns a signal.detected into a draft proposal
# ---------------------------------------------------------------------------

def handle_catalog_builder(conn: psycopg.Connection, env: Envelope) -> list[Envelope]:
    p = env.payload
    entity_key = p.get("entity_key") or _slug(p["title"])
    category = p.get("category_slug", "phones")
    is_demo = bool(p.get("demo", False))

    # Deduplicate against already-live products or already-open proposals.
    existing_product = conn.execute(
        "SELECT id FROM products WHERE entity_key = %s", (entity_key,)
    ).fetchone()
    if existing_product:
        return []

    existing_prop = ledger.find_open_proposal(conn, "new_product", entity_key)
    if existing_prop:
        return []

    draft_payload = {
        "canonical_name": p["title"],
        "brand": p.get("brand"),
        "model": p.get("model"),
        "category_slug": category,
        "price_range_ngn": p.get("price_range_ngn"),
        "listings": p.get("listings", []),
        "specs": p.get("specs", {}),
        "region": p.get("region", "Lagos · Abuja"),
        "signal_strength": p.get("strength", 70),
        "evidence": p["evidence"],
        "demo": is_demo,
    }
    pid = ledger.create_proposal(
        conn,
        type="new_product",
        title=p["title"],
        created_by="agent.catalog_builder",
        entity_key=entity_key,
        category_slug=category,
        payload=draft_payload,
        risk_score=int(p.get("risk_score", 35)),
        demo=is_demo,
    )
    ledger.transition(conn, pid, "drafted", "agent.catalog_builder", "drafted from signal")

    return [
        env.child(
            type="proposal.created",
            from_agent="agent.catalog_builder",
            to=["agent.approval"],
            correlation_id=pid,
            payload={
                "proposal_id": pid,
                "entity_key": entity_key,
                "category_slug": category,
                "title": p["title"],
                "evidence": p["evidence"],
            },
        )
    ]


# ---------------------------------------------------------------------------
# 2. Approval Agent: quality checks + recommendation to the founder
# ---------------------------------------------------------------------------

def handle_approval(conn: psycopg.Connection, env: Envelope) -> list[Envelope]:
    pid = env.payload["proposal_id"]
    prop = conn.execute("SELECT * FROM proposals WHERE id = %s FOR UPDATE", (pid,)).fetchone()
    if prop is None or prop["state"] != "drafted":
        return []

    ledger.transition(conn, pid, "under_review", "agent.approval", "policy and evidence checks")
    payload = prop["payload"] or {}
    evidence = payload.get("evidence") or []
    listings = payload.get("listings") or []

    reasons: list[str] = []
    risks: list[str] = []

    if len(evidence) == 0:
        ledger.transition(conn, pid, "auto_rejected", "agent.approval", "missing evidence")
        return []

    if len(listings) >= 2:
        reasons.append(f"{len(listings)} independent merchants list it")
    else:
        risks.append("Only 1 merchant listing found so far")

    strength = float(payload.get("signal_strength") or 0)
    if strength >= 70:
        reasons.append(f"Strong demand signal ({strength:.0f}/100) in {payload.get('region', 'Nigeria')}")
    else:
        risks.append(f"Moderate demand signal ({strength:.0f}/100)")

    prices = [int(l["price_ngn"]) for l in listings if l.get("price_ngn")]
    if prices and max(prices) > min(prices) * 1.6:
        risks.append("Wide price spread across merchants; possible grey-market or refurb units")
    elif prices:
        reasons.append(f"Consistent NGN pricing (₦{min(prices):,} – ₦{max(prices):,})")

    recommendation = "approve" if not risks or len(reasons) >= 2 else "revise"
    confidence = 0.84 if len(reasons) >= 2 and not risks else 0.72

    result = {
        "recommendation": recommendation,
        "confidence": confidence,
        "reasons": reasons,
        "risks": risks,
        "evidence_count": len(evidence),
    }
    ledger.add_assessment(conn, pid, "agent.approval", "approval", result, confidence)
    conn.execute(
        "UPDATE proposals SET scores = scores || %s, updated_at = now() WHERE id = %s",
        (Jsonb({"approval_confidence": confidence, "recommendation": recommendation}), pid),
    )

    ledger.transition(conn, pid, "assessed", "agent.approval", f"recommended {recommendation}")
    ledger.transition(conn, pid, "awaiting_founder", "agent.approval", "queued for Mission Control")

    return [
        env.child(
            type="proposal.recommendation",
            from_agent="agent.approval",
            to=["agent.chief_of_staff"],
            correlation_id=pid,
            payload={"proposal_id": pid, **result},
        )
    ]


# ---------------------------------------------------------------------------
# 3. Product Manager: publishes approved proposals into the live catalogue
# ---------------------------------------------------------------------------

def handle_product_manager(conn: psycopg.Connection, env: Envelope) -> list[Envelope]:
    if env.payload.get("decision") != "approve":
        return []
    pid = env.payload["proposal_id"]
    prop = conn.execute("SELECT * FROM proposals WHERE id = %s FOR UPDATE", (pid,)).fetchone()
    if prop is None or prop["state"] != "approved":
        return []

    payload = prop["payload"] or {}
    product_id = new_id("prd")
    conn.execute(
        """
        INSERT INTO products (
            id, entity_key, canonical_name, brand, model, category_slug,
            specs, status, owner_agent, proposal_id, demo
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, 'live', 'agent.product_manager', %s, %s)
        ON CONFLICT (entity_key) DO NOTHING
        """,
        (
            product_id,
            prop["entity_key"] or _slug(prop["title"]),
            payload.get("canonical_name") or prop["title"],
            payload.get("brand"),
            payload.get("model"),
            prop["category_slug"],
            Jsonb(payload.get("specs") or {}),
            pid,
            prop["demo"],
        ),
    )

    today = datetime.now(UTC).date()
    for item in payload.get("listings") or []:
        lid = new_id("lst")
        conn.execute(
            """
            INSERT INTO listings (id, product_id, merchant, url, condition, warranty, in_stock, last_seen)
            VALUES (%s, %s, %s, %s, %s, %s, %s, now())
            ON CONFLICT (product_id, url) DO NOTHING
            """,
            (
                lid, product_id, item["merchant"], item["url"],
                item.get("condition", "new"), item.get("warranty"), item.get("in_stock", True),
            ),
        )
        if item.get("price_ngn"):
            conn.execute(
                """
                INSERT INTO price_points (listing_id, day, price_ngn)
                VALUES (%s, %s, %s)
                ON CONFLICT (listing_id, day) DO UPDATE SET price_ngn = EXCLUDED.price_ngn
                """,
                (lid, today, int(item["price_ngn"])),
            )

    ledger.transition(conn, pid, "published", "agent.product_manager", f"published as {product_id}")
    ledger.transition(conn, pid, "managed", "agent.product_manager", "assigned to Product Manager")

    return [
        env.child(
            type="product.published",
            from_agent="agent.product_manager",
            to=["agent.chief_of_staff"],
            correlation_id=pid,
            payload={"proposal_id": pid, "product_id": product_id, "title": prop["title"]},
        )
    ]


# ---------------------------------------------------------------------------
# 4. Chief of Staff: logs briefs and tracks executive summary
# ---------------------------------------------------------------------------

def handle_chief_of_staff(conn: psycopg.Connection, env: Envelope) -> list[Envelope]:
    # Chief of Staff observes recommendations and publishes; no extra messages needed
    # unless a daily brief is explicitly triggered.
    return []


def register_all() -> None:
    bus.clear_subscribers()
    bus.subscribe("agent.catalog_builder", "signal.detected", handle_catalog_builder)
    bus.subscribe("agent.approval", "proposal.created", handle_approval)
    bus.subscribe("agent.product_manager", "decision.made", handle_product_manager)
    bus.subscribe("agent.chief_of_staff", "proposal.recommendation", handle_chief_of_staff)
    bus.subscribe("agent.chief_of_staff", "product.published", handle_chief_of_staff)


# ---------------------------------------------------------------------------
# Phase 0 demo round-trip trigger
# ---------------------------------------------------------------------------

DEMO_SAMPLES: list[dict[str, Any]] = [
    {
        "title": "Itel S25 Ultra 256GB",
        "brand": "Itel",
        "model": "S25 Ultra",
        "category_slug": "phones",
        "region": "Lagos · Abuja · Port Harcourt",
        "strength": 86,
        "risk_score": 28,
        "price_range_ngn": [228000, 249000],
        "specs": {"display": "6.78\" AMOLED 120Hz", "storage": "256GB / 8GB RAM", "battery": "5000mAh"},
        "listings": [
            {"merchant": "Jumia Nigeria", "url": "https://www.jumia.com.ng/demo/itel-s25-ultra", "price_ngn": 232000, "warranty": "12 months Carlcare"},
            {"merchant": "Slot Systems", "url": "https://slot.ng/demo/itel-s25-ultra", "price_ngn": 245000, "warranty": "12 months official"},
            {"merchant": "Konga", "url": "https://www.konga.com/demo/itel-s25-ultra", "price_ngn": 228500, "warranty": "12 months"},
        ],
    },
    {
        "title": "Felicity 5kVA 48V Hybrid Solar Inverter",
        "brand": "Felicity Solar",
        "model": "IVEM5048",
        "category_slug": "solar-inverters",
        "region": "Lagos · Abuja · Kano",
        "strength": 91,
        "risk_score": 32,
        "price_range_ngn": [595000, 660000],
        "specs": {"capacity": "5kVA / 48V", "mppt": "100A built-in", "waveform": "Pure sine wave"},
        "listings": [
            {"merchant": "Kara Nigeria", "url": "https://kara.com.ng/demo/felicity-5kva-hybrid", "price_ngn": 615000, "warranty": "24 months"},
            {"merchant": "Jumia Nigeria", "url": "https://www.jumia.com.ng/demo/felicity-5kva-hybrid", "price_ngn": 648000, "warranty": "24 months"},
        ],
    },
    {
        "title": "MTN 5G Broadband Router — Unlimited 100Mbps Plan",
        "brand": "MTN Nigeria",
        "model": "5G Broadband 100Mbps",
        "category_slug": "internet-data",
        "region": "Lagos · Abuja · Port Harcourt · Ibadan",
        "strength": 79,
        "risk_score": 25,
        "price_range_ngn": [30000, 30000],
        "specs": {"billing": "₦30,000 / month", "speed": "Up to 100 Mbps", "router_upfront": "₦50,000"},
        "listings": [
            {"merchant": "MTN Nigeria", "url": "https://www.mtn.ng/demo/5g-100mbps", "price_ngn": 30000, "warranty": "Official plan"},
        ],
    },
]


def run_demo_round_trip(conn: psycopg.Connection, index: int = 0) -> dict[str, Any]:
    """Emit one demo signal into the bus. Caller drains the bus to run the full pipeline."""
    sample = DEMO_SAMPLES[index % len(DEMO_SAMPLES)]
    now = datetime.now(UTC)
    suffix = new_id("d")[-4:].lower()
    entity_key = f"{_slug(sample['title'])}-{suffix}"
    evidence = [
        {"source": l["url"], "captured_at": now.isoformat(), "note": f"{l['merchant']} ₦{l['price_ngn']:,}"}
        for l in sample["listings"]
    ]
    sig_id = new_id("sig")
    env = Envelope(
        type="signal.detected",
        **{"from": "agent.marketplace_scout"},
        to=["agent.catalog_builder"],
        correlation_id=sig_id,
        payload={
            **sample,
            "entity_key": entity_key,
            "evidence": evidence,
            "demo": True,
        },
    )
    bus.publish(conn, env)
    conn.execute(
        """
        INSERT INTO signals (id, kind, entity_key, title, category_hint, strength, region, data, evidence, detected_by, message_id)
        VALUES (%s, 'listing', %s, %s, %s, %s, %s, %s, %s, 'agent.marketplace_scout', %s)
        """,
        (
            sig_id, entity_key, sample["title"], sample["category_slug"],
            sample["strength"], sample["region"], Jsonb(sample), Jsonb(evidence), env.id,
        ),
    )
    return {"signal_id": sig_id, "message_id": env.id, "title": sample["title"], "entity_key": entity_key}
