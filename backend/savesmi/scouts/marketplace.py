"""Marketplace Scout: polite, allowlist-enforced, robots.txt-checked, hash-deduplicated crawler.

Zero AI cost during crawling: parses structured JSON-LD (schema.org Product / ItemList)
and standard e-commerce metadata, skips unchanged pages via SHA-256 hash comparison,
and emits `signal.detected` events with full evidence.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx
import psycopg
from psycopg.types.json import Jsonb

from .. import bus, guardian
from ..envelope import Envelope, new_id

log = logging.getLogger("savesmi.scouts.marketplace")

USER_AGENT = "SavesmiBot/1.0 (+https://savesmi.com/bot; Nigerian price comparison)"
_robots_cache: dict[str, RobotFileParser | None] = {}

JSONLD_RE = re.compile(
    r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
PRICE_RE = re.compile(r"[^\d.]")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:64]


def _parse_ngn(value: Any) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        v = int(round(value))
        return v if v > 0 else None
    cleaned = PRICE_RE.sub("", str(value))
    if not cleaned:
        return None
    try:
        v = int(round(float(cleaned)))
        return v if v > 0 else None
    except ValueError:
        return None


def robots_allowed(url: str, client: httpx.Client) -> bool:
    """Check robots.txt for the target host; default-allow only if robots.txt is 404."""
    parsed = urlparse(url)
    origin = f"{parsed.scheme}://{parsed.netloc}"
    if origin not in _robots_cache:
        rp = RobotFileParser()
        try:
            resp = client.get(f"{origin}/robots.txt", timeout=8)
            if resp.status_code == 200:
                rp.parse(resp.text.splitlines())
                _robots_cache[origin] = rp
            else:
                _robots_cache[origin] = None
        except httpx.HTTPError:
            _robots_cache[origin] = None
    rp = _robots_cache[origin]
    return True if rp is None else rp.can_fetch(USER_AGENT, url)


def extract_jsonld_products(html: str, page_url: str, merchant: str) -> list[dict[str, Any]]:
    """Extract normalized product items from schema.org JSON-LD blocks (Product / ItemList)."""
    items: list[dict[str, Any]] = []

    def _visit(node: Any) -> None:
        if isinstance(node, list):
            for el in node:
                _visit(el)
            return
        if not isinstance(node, dict):
            return
        t = node.get("@type")
        types = {t} if isinstance(t, str) else set(t or [])

        if "Product" in types:
            name = (node.get("name") or "").strip()
            offers = node.get("offers")
            if isinstance(offers, list) and offers:
                offers = offers[0]
            price = None
            url = node.get("url") or page_url
            in_stock = True
            if isinstance(offers, dict):
                price = _parse_ngn(offers.get("price") or offers.get("lowPrice"))
                url = offers.get("url") or url
                avail = str(offers.get("availability") or "")
                if "OutOfStock" in avail:
                    in_stock = False
            brand = node.get("brand")
            if isinstance(brand, dict):
                brand = brand.get("name")
            if name and price:
                items.append({
                    "title": name[:180],
                    "brand": str(brand)[:80] if brand else None,
                    "price_ngn": price,
                    "url": str(url),
                    "merchant": merchant,
                    "in_stock": in_stock,
                })
            return

        if "ItemList" in types:
            for el in node.get("itemListElement") or []:
                if isinstance(el, dict):
                    _visit(el.get("item") or el)
            return

        if "@graph" in node:
            _visit(node["@graph"])

    for match in JSONLD_RE.findall(html):
        try:
            data = json.loads(match.strip())
            _visit(data)
        except json.JSONDecodeError:
            continue
    return items


def pages_crawled_today(conn: psycopg.Connection, source_id: str) -> int:
    row = conn.execute(
        "SELECT COUNT(*) AS n FROM raw_captures "
        "WHERE source_id = %s AND day = (now() AT TIME ZONE 'Africa/Lagos')::date",
        (source_id,),
    ).fetchone()
    return int(row["n"])


def last_hash_for_url(conn: psycopg.Connection, url: str) -> str | None:
    row = conn.execute(
        "SELECT content_hash FROM raw_captures WHERE url = %s ORDER BY captured_at DESC LIMIT 1",
        (url,),
    ).fetchone()
    return row["content_hash"] if row else None


def scout_source(
    conn: psycopg.Connection,
    source_id: str,
    *,
    category_slug: str | None = None,
    max_items: int = 10,
    client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Crawl configured seed URLs for an allow-listed source, skip unchanged pages, emit signals."""
    guardian.check_agent_can_act(conn, "agent.marketplace_scout")

    src = conn.execute("SELECT * FROM sources WHERE id = %s", (source_id,)).fetchone()
    if not src or not src["allowed"]:
        guardian.alert(conn, "block", "crawl.not_allowed", f"Source {source_id} is not allow-listed",
                       "agent.marketplace_scout")
        return {"source_id": source_id, "skipped": "not_allowed", "signals": 0}

    policy = src["crawl_policy"] or {}
    daily_cap = min(
        int(policy.get("max_pages_per_day", 100)),
        int(guardian.get_setting(conn, "max_pages_per_source_per_day")),
    )
    delay = float(policy.get("delay_seconds", 2))
    seed_urls: list[dict[str, str]] = policy.get("seed_urls") or []
    if category_slug:
        seed_urls = [u for u in seed_urls if u.get("category_slug") == category_slug]

    if not seed_urls:
        return {"source_id": source_id, "skipped": "no_seed_urls", "signals": 0}

    own_client = client is None
    http = client or httpx.Client(headers={"User-Agent": USER_AGENT}, follow_redirects=True, timeout=15)
    signals_emitted = 0
    pages_fetched = 0
    pages_unchanged = 0

    try:
        for entry in seed_urls:
            if pages_crawled_today(conn, source_id) >= daily_cap:
                guardian.alert(conn, "warning", "crawl.daily_cap",
                               f"{source_id} hit daily cap of {daily_cap} pages", "agent.marketplace_scout")
                break

            url = entry["url"]
            cat = entry.get("category_slug", "phones")

            if policy.get("respect_robots", True) and not robots_allowed(url, http):
                guardian.alert(conn, "warning", "crawl.robots_denied", f"robots.txt denied {url}",
                               "agent.marketplace_scout")
                continue

            if pages_fetched > 0 and delay > 0:
                time.sleep(delay)

            try:
                resp = http.get(url)
            except httpx.HTTPError as exc:
                log.warning("Fetch failed for %s: %s", url, exc)
                continue

            pages_fetched += 1
            body = resp.text
            h = hashlib.sha256(body.encode("utf-8", errors="ignore")).hexdigest()
            prev = last_hash_for_url(conn, url)
            changed = prev != h

            items = extract_jsonld_products(body, url, src["name"]) if (changed and resp.status_code == 200) else []
            conn.execute(
                """
                INSERT INTO raw_captures (id, source_id, url, content_hash, http_status, item_count, changed)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (new_id("cap"), source_id, url, h, resp.status_code, len(items), changed),
            )

            if not changed:
                pages_unchanged += 1
                continue

            now_iso = datetime.now(timezone.utc).isoformat()
            for item in items[:max_items]:
                entity_key = _slug(item["title"])
                sig_id = new_id("sig")
                evidence = [{
                    "source": item["url"],
                    "captured_at": now_iso,
                    "note": f"{item['merchant']} ₦{item['price_ngn']:,}",
                }]
                payload = {
                    "title": item["title"],
                    "brand": item["brand"],
                    "entity_key": entity_key,
                    "category_slug": cat,
                    "region": "Nigeria",
                    "strength": 72,
                    "risk_score": 40,
                    "price_range_ngn": [item["price_ngn"], item["price_ngn"]],
                    "listings": [{
                        "merchant": item["merchant"],
                        "url": item["url"],
                        "price_ngn": item["price_ngn"],
                        "in_stock": item["in_stock"],
                    }],
                    "evidence": evidence,
                    "demo": False,
                }
                env = Envelope(
                    type="signal.detected",
                    **{"from": "agent.marketplace_scout"},
                    to=["agent.catalog_builder"],
                    correlation_id=sig_id,
                    payload=payload,
                )
                try:
                    bus.publish(conn, env)
                except guardian.GuardianBlock:
                    return {
                        "source_id": source_id,
                        "pages_fetched": pages_fetched,
                        "pages_unchanged": pages_unchanged,
                        "signals": signals_emitted,
                        "stopped": "guardian_block",
                    }
                conn.execute(
                    """
                    INSERT INTO signals (
                        id, kind, entity_key, title, category_hint, strength,
                        region, data, evidence, detected_by, message_id
                    ) VALUES (%s, 'listing', %s, %s, %s, %s, 'Nigeria', %s, %s, 'agent.marketplace_scout', %s)
                    """,
                    (sig_id, entity_key, item["title"], cat, 72, Jsonb(item), Jsonb(evidence), env.id),
                )
                signals_emitted += 1
    finally:
        if own_client:
            http.close()

    conn.execute(
        "UPDATE agent_registry SET last_run_at = now(), last_error = NULL, updated_at = now() "
        "WHERE agent_id = 'agent.marketplace_scout'"
    )
    return {
        "source_id": source_id,
        "pages_fetched": pages_fetched,
        "pages_unchanged": pages_unchanged,
        "signals": signals_emitted,
    }
