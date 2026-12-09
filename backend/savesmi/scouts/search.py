"""Search & Demand Scout: reads Google Trends Nigeria RSS (zero AI cost) and emits demand signals."""

from __future__ import annotations

import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from typing import Any

import httpx
import psycopg
from psycopg.types.json import Jsonb

from .. import bus, guardian
from ..envelope import Envelope, new_id

log = logging.getLogger("savesmi.scouts.search")

TRENDS_NG_RSS = "https://trends.google.com/trending/rss?geo=NG"

# Keyword hints mapping Nigerian search queries to our 7 launch categories.
CATEGORY_KEYWORDS: dict[str, tuple[str, ...]] = {
    "phones": ("iphone", "samsung", "tecno", "infinix", "itel", "redmi", "xiaomi", "oppo", "pixel", "phone", "smartphone"),
    "solar-inverters": ("solar", "inverter", "felicity", "luminous", "lithium", "battery", "panel", "power station", "ecoflow", "oraimo power"),
    "generators": ("generator", "elepaq", "sumec", "firman", "mikano", "thermocool gen", "lutian"),
    "laptops": ("laptop", "macbook", "hp ", "dell ", "lenovo", "thinkpad", "asus", "acer"),
    "appliances": ("fridge", "freezer", "air conditioner", "ac ", "washing machine", "blender", "microwave", "hisense", "haier", "scanfrost", "lg tv"),
    "internet-data": ("starlink", "mtn 5g", "airtel 5g", "glo ", "spectranet", "fibre", "fiber", "data plan", "router", "mifi"),
    "online-learning": ("coursera", "udemy", "altschool", "jamb", "waec", "ielts", "utme", "coding bootcamp", "online course"),
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:64]


def classify_query(query: str) -> str | None:
    q = f" {query.lower()} "
    for slug, keywords in CATEGORY_KEYWORDS.items():
        if any(kw in q for kw in keywords):
            return slug
    return None


def parse_trends_rss(xml_text: str) -> list[dict[str, Any]]:
    root = ET.fromstring(xml_text)
    items: list[dict[str, Any]] = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or TRENDS_NG_RSS).strip()
        traffic = ""
        for child in item:
            if child.tag.endswith("approx_traffic") and child.text:
                traffic = child.text.strip()
        if title:
            items.append({"query": title, "link": link, "approx_traffic": traffic})
    return items


def run_search_scout(
    conn: psycopg.Connection,
    *,
    client: httpx.Client | None = None,
    xml_override: str | None = None,
) -> dict[str, Any]:
    """Fetch Google Trends Nigeria RSS, match against launch categories, emit demand signals."""
    guardian.check_agent_can_act(conn, "agent.search_scout")

    if xml_override is not None:
        xml_text = xml_override
    else:
        own = client is None
        http = client or httpx.Client(timeout=12, follow_redirects=True)
        try:
            resp = http.get(TRENDS_NG_RSS)
            resp.raise_for_status()
            xml_text = resp.text
        except httpx.HTTPError as exc:
            conn.execute(
                "UPDATE agent_registry SET last_error = %s, updated_at = now() WHERE agent_id = 'agent.search_scout'",
                (str(exc)[:300],),
            )
            return {"ok": False, "error": str(exc), "signals": 0}
        finally:
            if own:
                http.close()

    entries = parse_trends_rss(xml_text)
    now_iso = datetime.now(timezone.utc).isoformat()
    emitted = 0

    for entry in entries:
        cat = classify_query(entry["query"])
        if not cat:
            continue
        sig_id = new_id("sig")
        entity_key = _slug(entry["query"])
        evidence = [{
            "source": entry["link"],
            "captured_at": now_iso,
            "note": f"Google Trends NG ({entry['approx_traffic'] or 'rising'})",
        }]
        payload = {
            "title": entry["query"],
            "entity_key": entity_key,
            "category_slug": cat,
            "region": "Nigeria (Google Trends)",
            "strength": 80,
            "risk_score": 45,
            "listings": [],
            "evidence": evidence,
            "demo": False,
        }
        env = Envelope(
            type="signal.detected",
            **{"from": "agent.search_scout"},
            to=["agent.catalog_builder"],
            correlation_id=sig_id,
            payload=payload,
        )
        try:
            bus.publish(conn, env)
        except guardian.GuardianBlock:
            break
        conn.execute(
            """
            INSERT INTO signals (
                id, kind, entity_key, title, category_hint, strength,
                region, data, evidence, detected_by, message_id
            ) VALUES (%s, 'search', %s, %s, %s, 80, 'Nigeria', %s, %s, 'agent.search_scout', %s)
            """,
            (sig_id, entity_key, entry["query"], cat, Jsonb(entry), Jsonb(evidence), env.id),
        )
        emitted += 1

    conn.execute(
        "UPDATE agent_registry SET last_run_at = now(), last_error = NULL, updated_at = now() "
        "WHERE agent_id = 'agent.search_scout'"
    )
    return {"ok": True, "checked": len(entries), "signals": emitted}
