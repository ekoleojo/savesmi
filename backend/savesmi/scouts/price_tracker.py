"""Tiered Price Tracker: Budget Mode refresh (hot daily, warm 3d, cold 7d) + price-drop alerts."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

import httpx
import psycopg
from psycopg.types.json import Jsonb

from .. import bus, guardian
from ..envelope import Envelope, new_id
from .marketplace import USER_AGENT, extract_jsonld_products, robots_allowed

log = logging.getLogger("savesmi.scouts.price_tracker")

DROP_ALERT_PCT = 8.0  # Emit a price_drop signal when price falls >= 8%.


def due_listings(conn: psycopg.Connection, limit: int = 50) -> list[dict[str, Any]]:
    """Return live non-demo listings due for a refresh according to their Budget Mode tier."""
    return conn.execute(
        """
        SELECT l.id, l.product_id, l.merchant, l.url, l.tier, l.last_seen,
               p.canonical_name, p.entity_key, p.category_slug,
               (SELECT pp.price_ngn FROM price_points pp
                WHERE pp.listing_id = l.id ORDER BY pp.day DESC LIMIT 1) AS last_price_ngn
        FROM listings l
        JOIN products p ON p.id = l.product_id
        WHERE p.status = 'live' AND p.demo = false AND (
            l.last_seen IS NULL
            OR (l.tier = 'hot'  AND l.last_seen < now() - interval '20 hours')
            OR (l.tier = 'warm' AND l.last_seen < now() - interval '68 hours')
            OR (l.tier = 'cold' AND l.last_seen < now() - interval '164 hours')
        )
        ORDER BY CASE l.tier WHEN 'hot' THEN 1 WHEN 'warm' THEN 2 ELSE 3 END, l.last_seen ASC NULLS FIRST
        LIMIT %s
        """,
        (limit,),
    ).fetchall()


def record_price_check(
    conn: psycopg.Connection,
    listing: dict[str, Any],
    new_price_ngn: int,
    *,
    in_stock: bool = True,
) -> dict[str, Any]:
    """Upsert today's single price point and emit a price_drop signal if it fell >= 8%."""
    today = datetime.now(timezone.utc).date()
    conn.execute(
        "INSERT INTO price_points (listing_id, day, price_ngn) VALUES (%s, %s, %s) "
        "ON CONFLICT (listing_id, day) DO UPDATE SET price_ngn = EXCLUDED.price_ngn, captured_at = now()",
        (listing["id"], today, new_price_ngn),
    )
    conn.execute(
        "UPDATE listings SET in_stock = %s, last_seen = now() WHERE id = %s",
        (in_stock, listing["id"]),
    )

    prev = listing.get("last_price_ngn")
    dropped = False
    if prev and new_price_ngn < prev:
        pct = ((prev - new_price_ngn) / prev) * 100.0
        if pct >= DROP_ALERT_PCT:
            dropped = True
            sig_id = new_id("sig")
            now_iso = datetime.now(timezone.utc).isoformat()
            evidence = [{
                "source": listing["url"],
                "captured_at": now_iso,
                "note": f"{listing['merchant']} dropped {pct:.1f}% (₦{prev:,} -> ₦{new_price_ngn:,})",
            }]
            bus.publish(
                conn,
                Envelope(
                    type="signal.detected",
                    **{"from": "agent.price_tracker"},
                    to=["agent.chief_of_staff"],
                    correlation_id=sig_id,
                    priority="high",
                    payload={
                        "kind": "price_drop",
                        "product_id": listing["product_id"],
                        "title": listing["canonical_name"],
                        "merchant": listing["merchant"],
                        "old_price_ngn": prev,
                        "new_price_ngn": new_price_ngn,
                        "drop_pct": round(pct, 1),
                        "evidence": evidence,
                    },
                ),
            )
            conn.execute(
                """
                INSERT INTO signals (
                    id, kind, entity_key, title, category_hint, strength,
                    region, data, evidence, detected_by
                ) VALUES (%s, 'price_drop', %s, %s, %s, %s, 'Nigeria', %s, %s, 'agent.price_tracker')
                """,
                (
                    sig_id, listing["entity_key"], listing["canonical_name"],
                    listing["category_slug"], min(99, round(pct * 3, 1)),
                    Jsonb({"old_price_ngn": prev, "new_price_ngn": new_price_ngn, "drop_pct": round(pct, 1)}),
                    Jsonb(evidence),
                ),
            )
    return {"listing_id": listing["id"], "price_ngn": new_price_ngn, "dropped": dropped}


def run_price_tracker(
    conn: psycopg.Connection,
    *,
    limit: int = 50,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    guardian.check_agent_can_act(conn, "agent.price_tracker")
    rows = due_listings(conn, limit=limit)
    if not rows:
        return {"checked": 0, "updated": 0, "drops": 0}

    own = client is None
    http = client or httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=12)
    updated = 0
    drops = 0
    try:
        for row in rows:
            if not robots_allowed(row["url"], http):
                continue
            try:
                resp = http.get(row["url"])
                if resp.status_code != 200:
                    continue
                items = extract_jsonld_products(resp.text, row["url"], row["merchant"])
                if not items:
                    continue
                res = record_price_check(conn, row, items[0]["price_ngn"], in_stock=items[0]["in_stock"])
                updated += 1
                if res["dropped"]:
                    drops += 1
            except httpx.HTTPError as exc:
                log.warning("Price check failed for %s: %s", row["url"], exc)
    finally:
        if own:
            http.close()

    conn.execute(
        "UPDATE agent_registry SET last_run_at = now(), last_error = NULL, updated_at = now() "
        "WHERE agent_id = 'agent.price_tracker'"
    )
    return {"checked": len(rows), "updated": updated, "drops": drops}
