"""Phase 3 Public Consumer API: read-only approved catalogue, price alerts, affiliate tracking, Concierge."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from . import guardian, llm
from .db import tx
from .envelope import new_id
from .scouts.macro import latest_macro

log = logging.getLogger("savesmi.public")

router = APIRouter(prefix="/api/public", tags=["public"])

MAX_CONCIERGE_PER_DAY = 200


class PriceAlertIn(BaseModel):
    product_id: str = Field(min_length=3, max_length=64)
    channel: str = Field(pattern="^(whatsapp|email)$")
    contact: str = Field(min_length=5, max_length=200)
    target_price_ngn: int = Field(gt=0, le=500_000_000)
    ndpa_consent: bool = True


class ConciergeIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class ConciergeAnswerAI(BaseModel):
    answer: str = Field(max_length=700)
    recommended_product_ids: list[str] = Field(default_factory=list, max_length=3)
    follow_up_tip: str | None = Field(default=None, max_length=200)


def _fetch_products_summary(conn, category_slug: str | None = None, q: str | None = None, limit: int = 40) -> list[dict[str, Any]]:
    where = ["p.status = 'live'"]
    params: list[Any] = []
    if category_slug:
        where.append("p.category_slug = %s")
        params.append(category_slug)
    if q:
        where.append("(p.canonical_name ILIKE %s OR COALESCE(p.brand, '') ILIKE %s OR COALESCE(p.category_slug, '') ILIKE %s)")
        like = f"%{q.strip()}%"
        params.extend([like, like, like])
    params.append(limit)

    sql = f"""
        SELECT p.id, p.canonical_name, p.brand, p.model, p.category_slug, p.specs, p.demo, p.created_at,
               c.name AS category_name, c.vertical,
               COUNT(DISTINCT l.id) AS merchant_count,
               MIN(pp.price_ngn) AS min_price_ngn,
               MAX(pp.price_ngn) AS max_price_ngn,
               MAX(l.last_seen) AS price_checked_at,
               pr.scores AS proposal_scores,
               pr.payload->>'region' AS region,
               pr.payload->>'summary' AS summary
        FROM products p
        LEFT JOIN categories c ON c.slug = p.category_slug
        LEFT JOIN listings l ON l.product_id = p.id
        LEFT JOIN price_points pp ON pp.listing_id = l.id
        LEFT JOIN proposals pr ON pr.id = p.proposal_id
        WHERE {' AND '.join(where)}
        GROUP BY p.id, c.name, c.vertical, pr.scores, pr.payload
        ORDER BY p.created_at DESC
        LIMIT %s
    """
    return conn.execute(sql, params).fetchall()


@router.get("/home")
def public_home(category: str | None = None, q: str | None = None) -> dict[str, Any]:
    with tx() as conn:
        categories = conn.execute(
            """
            SELECT c.slug, c.name, c.vertical, c.icon,
                   COUNT(p.id) FILTER (WHERE p.status = 'live') AS product_count
            FROM categories c
            LEFT JOIN products p ON p.category_slug = c.slug
            WHERE c.status = 'live'
            GROUP BY c.slug
            ORDER BY c.vertical ASC, c.name ASC
            """
        ).fetchall()
        products = _fetch_products_summary(conn, category_slug=category, q=q, limit=40)
        macro = latest_macro(conn)
        clicks_total = conn.execute("SELECT COUNT(*) AS n FROM affiliate_clicks").fetchone()["n"]
    return {
        "categories": categories,
        "products": products,
        "macro": macro,
        "stats": {
            "live_products": len(products),
            "categories": len(categories),
            "tracked_clicks": clicks_total,
        },
    }


@router.get("/products/{product_id}")
def public_product_detail(product_id: str) -> dict[str, Any]:
    with tx() as conn:
        prod = conn.execute(
            """
            SELECT p.*, c.name AS category_name, c.vertical,
                   pr.scores AS proposal_scores, pr.payload AS proposal_payload
            FROM products p
            LEFT JOIN categories c ON c.slug = p.category_slug
            LEFT JOIN proposals pr ON pr.id = p.proposal_id
            WHERE p.id = %s AND p.status = 'live'
            """,
            (product_id,),
        ).fetchone()
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found")

        listings = conn.execute(
            """
            SELECT l.id, l.merchant, l.url, l.affiliate_url, l.short_slug, l.cta_label,
                   l.condition, l.warranty, l.in_stock, l.last_seen,
                   (SELECT pp.price_ngn FROM price_points pp
                    WHERE pp.listing_id = l.id ORDER BY pp.day DESC LIMIT 1) AS price_ngn
            FROM listings l
            WHERE l.product_id = %s
            ORDER BY price_ngn ASC NULLS LAST
            """,
            (product_id,),
        ).fetchall()

        price_history = conn.execute(
            """
            SELECT pp.day, MIN(pp.price_ngn) AS min_price_ngn, MAX(pp.price_ngn) AS max_price_ngn
            FROM price_points pp
            JOIN listings l ON l.id = pp.listing_id
            WHERE l.product_id = %s
            GROUP BY pp.day
            ORDER BY pp.day ASC
            LIMIT 90
            """,
            (product_id,),
        ).fetchall()

        forecast = None
        if prod.get("proposal_id"):
            fc = conn.execute(
                "SELECT result, confidence, created_at FROM assessments "
                "WHERE proposal_id = %s AND kind = 'forecast' ORDER BY created_at DESC LIMIT 1",
                (prod["proposal_id"],),
            ).fetchone()
            if fc:
                forecast = fc["result"]

        macro = latest_macro(conn)

    payload = prod.pop("proposal_payload", None) or {}
    return {
        "product": prod,
        "summary": payload.get("summary") or "",
        "market_context_ng": payload.get("market_context_ng") or "",
        "pros": payload.get("pros") or [],
        "cons": payload.get("cons") or [],
        "region": payload.get("region") or "Nigeria",
        "listings": listings,
        "price_history": price_history,
        "forecast": forecast,
        "macro": macro,
    }


@router.post("/alerts")
def create_price_alert(body: PriceAlertIn) -> dict[str, Any]:
    if not body.ndpa_consent:
        raise HTTPException(status_code=400, detail="NDPA consent is required to receive price alerts")
    with tx() as conn:
        prod = conn.execute(
            "SELECT id, canonical_name FROM products WHERE id = %s AND status = 'live'", (body.product_id,)
        ).fetchone()
        if not prod:
            raise HTTPException(status_code=404, detail="Product not found")
        aid = new_id("alr")
        conn.execute(
            """
            INSERT INTO price_alerts (id, product_id, channel, contact, target_price_ngn, ndpa_consent)
            VALUES (%s, %s, %s, %s, %s, true)
            """,
            (aid, body.product_id, body.channel, body.contact.strip(), body.target_price_ngn),
        )
    return {
        "id": aid,
        "product_name": prod["canonical_name"],
        "channel": body.channel,
        "target_price_ngn": body.target_price_ngn,
    }


@router.get("/out/{listing_id}")
def affiliate_redirect(listing_id: str, request: Request, src: str = "product_page"):
    """Log an affiliate click with source attribution and redirect to the referral/merchant URL."""
    clean_src = (src or "product_page").strip()[:40]
    with tx() as conn:
        row = conn.execute(
            "SELECT id, product_id, merchant, url, affiliate_url FROM listings WHERE id = %s",
            (listing_id,),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Listing not found")
        dest = row["affiliate_url"] or row["url"]
        conn.execute(
            "INSERT INTO affiliate_clicks (product_id, listing_id, merchant, destination_url, referrer, source) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (row["product_id"], row["id"], row["merchant"], dest, request.headers.get("referer"), clean_src),
        )
    return RedirectResponse(url=dest, status_code=status.HTTP_302_FOUND)


@router.get("/go/{slug}")
def short_link_redirect(slug: str, request: Request, src: str = "short_link"):
    """Branded short link (e.g. savesmi.com/go/miva?src=whatsapp) -> logs click and 302 redirects."""
    clean_src = (src or "short_link").strip()[:40]
    with tx() as conn:
        row = conn.execute(
            "SELECT id, product_id, merchant, url, affiliate_url FROM listings WHERE short_slug = %s",
            (slug.lower().strip(),),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Short link not found")
        dest = row["affiliate_url"] or row["url"]
        conn.execute(
            "INSERT INTO affiliate_clicks (product_id, listing_id, merchant, destination_url, referrer, source) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (row["product_id"], row["id"], row["merchant"], dest, request.headers.get("referer"), clean_src),
        )
    return RedirectResponse(url=dest, status_code=status.HTTP_302_FOUND)


@router.post("/concierge")
def ask_concierge(body: ConciergeIn) -> dict[str, Any]:
    """Ask Savesmi Concierge — read-only over live approved products, capped daily."""
    with tx() as conn:
        try:
            guardian.check_agent_can_act(conn, "agent.concierge")
        except guardian.GuardianBlock as exc:
            raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc))

        chats_today = conn.execute(
            "SELECT COUNT(*) AS n FROM concierge_logs WHERE day = (now() AT TIME ZONE 'Africa/Lagos')::date"
        ).fetchone()["n"]
        if chats_today >= MAX_CONCIERGE_PER_DAY:
            raise HTTPException(status_code=429, detail="Daily Concierge limit reached — browse comparisons directly.")

        # Fetch all live products (small catalogue early on) so Concierge only recommends approved items.
        catalog = _fetch_products_summary(conn, limit=30)
        macro = latest_macro(conn)

        compact = [
            {
                "id": p["id"],
                "name": p["canonical_name"],
                "category": p["category_slug"],
                "min_ngn": p["min_price_ngn"],
                "max_ngn": p["max_price_ngn"],
                "merchants": p["merchant_count"],
                "verdict": (p.get("proposal_scores") or {}).get("verdict"),
                "specs": p.get("specs") or {},
            }
            for p in catalog
        ]

        answer = ""
        rec_ids: list[str] = []
        tip: str | None = None
        tokens = 0
        usd = 0.0

        if llm.available() and compact:
            prompt = (
                "You are Ask Savesmi, the helpful Nigerian consumer shopping concierge on savesmi.com. "
                "Answer the user's question concisely in Nigerian Naira (₦) using ONLY the approved catalogue JSON below. "
                "Never invent prices or products not in the catalogue. If no product matches, say so honestly and suggest "
                "checking back or setting a price alert.\n\n"
                f"USD/NGN rate: {float(macro['usd_ngn_official']) if macro else 'unknown'}\n"
                f"APPROVED CATALOGUE:\n{json.dumps(compact)}\n\n"
                f"USER QUESTION: {body.question}"
            )
            try:
                ai_ans, tokens, usd = llm.generate_structured(
                    conn,
                    agent_id="agent.concierge",
                    tier="fast",
                    prompt=prompt,
                    schema=ConciergeAnswerAI,
                )
                answer = ai_ans.answer
                valid_ids = {p["id"] for p in catalog}
                rec_ids = [pid for pid in ai_ans.recommended_product_ids if pid in valid_ids]
                tip = ai_ans.follow_up_tip
            except Exception as exc:
                log.warning("Concierge AI fallback (%s)", exc)

        if not answer:
            if compact:
                top = compact[:3]
                names = ", ".join(
                    f"{p['name']} (from ₦{p['min_ngn']:,})" if p["min_ngn"] else p["name"] for p in top
                )
                answer = f"Here are vetted Nigerian options currently live on Savesmi: {names}. Open any product to compare merchants and warranties."
                rec_ids = [p["id"] for p in top]
            else:
                answer = "Our agents are still populating approved products in this category. Check back shortly!"

        conn.execute(
            "INSERT INTO concierge_logs (id, question, answer, product_ids, tokens, usd) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            (new_id("con"), body.question, answer, rec_ids, tokens, usd),
        )
        conn.execute(
            "UPDATE agent_registry SET last_run_at = now(), last_error = NULL, updated_at = now() "
            "WHERE agent_id = 'agent.concierge'"
        )

    matched = [p for p in catalog if p["id"] in rec_ids]
    return {
        "answer": answer,
        "follow_up_tip": tip,
        "recommended": matched,
        "ai_assisted": tokens > 0,
    }
