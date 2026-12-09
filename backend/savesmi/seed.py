"""Idempotent seed: agent roster, Budget Mode settings, policy v1, categories and owner."""

from __future__ import annotations

from psycopg.types.json import Jsonb

from .config import get_settings
from .db import tx
from .guardian import DEFAULT_SETTINGS

POLICY_VERSION = "2026.12.1"

DEFAULT_POLICY = {
    "version": POLICY_VERSION,
    "mode": "budget_nightly",
    "evidence_required": True,
    "red_lines": [
        "Never publish a product or category without founder or authorised reviewer approval.",
        "Never spend money without explicit owner approval.",
        "Never scrape a source not on the allowlist or ignore robots.txt.",
        "Never store personal social media profiles (NDPA 2023).",
        "Never make an unverified 'lowest price' claim (FCCPC).",
    ],
    "autonomy_defaults": {
        "new_product": "L1",
        "new_category": "L1",
        "campaign": "L1",
        "price_refresh": "L1",
        "crawl_allowlisted": "L3",
    },
}

# Full agent organisation from blueprint section 2.1.
# Phase 0 agents start active; Phase 1-3 agents are registered as paused until their phase ships.
AGENTS = [
    ("agent.chief_of_staff", "Chief of Staff", "Executive", "Orchestrator & daily brief",
     "strong", ["proposal.recommendation", "decision.made", "product.published"], 0.25, "07:00 WAT daily", "active"),
    ("agent.guardian", "Guardian", "Governance", "Compliance, budget & quality auditor",
     "none", [], 0.00, "Every 15 min (rules)", "active"),
    ("agent.marketplace_scout", "Marketplace Scout", "Market Intelligence", "Scouts Nigerian e-commerce",
     "none", [], 0.05, "02:00 WAT daily", "active"),
    ("agent.search_scout", "Search & Demand Scout", "Market Intelligence", "Google Trends & on-site demand",
     "none", [], 0.05, "02:00 WAT daily", "active"),
    ("agent.macro_scout", "Macro & FX Scout", "Market Intelligence", "FX rates, fuel & tariff shifts",
     "fast", [], 0.05, "10:00 WAT daily", "active"),
    ("agent.social_scout", "Social & Community Scout", "Market Intelligence", "Public social demand signals",
     "fast", [], 0.10, "2x/week (Phase 2)", "paused"),
    ("agent.price_tracker", "Price Tracker", "Market Intelligence", "Tiered merchant price checks",
     "none", [], 0.05, "Hot daily / warm 3d / cold 7d", "active"),
    ("agent.catalog_builder", "Catalog Builder", "Catalogue", "De-duplicates signals into draft pages",
     "fast", ["signal.detected"], 0.30, "04:00 WAT batch", "active"),
    ("agent.approval", "Approval Agent", "Review Board", "Quality gate & founder recommendation",
     "fast", ["proposal.created"], 0.20, "05:00 WAT batch", "active"),
    ("agent.analyst", "Analyst Agent", "Review Board", "Demand forecast & buy-or-wait verdict",
     "strong", ["proposal.recommendation"], 0.30, "05:30 WAT (score >= 60)", "active"),
    ("agent.marketing", "Marketing Agent", "Review Board", "Campaign plans & copy drafts",
     "fast", ["product.published"], 0.15, "Post-approval (max 5/wk)", "active"),
    ("agent.product_manager", "Product Manager", "Operations", "Publishes & manages live products",
     "fast", ["decision.made"], 0.15, "Weekly + on approval", "active"),
    ("agent.concierge", "Concierge", "Operations", "Consumer 'Ask Savesmi' (Phase 3)",
     "fast", [], 0.20, "On demand (capped 200/day)", "active"),
    ("agent.affiliate_scout", "Affiliate Scout", "Market Intelligence", "Discovers high-payout NG/diaspora referral programmes",
     "fast", [], 0.05, "Sunday 04:00 WAT weekly", "active"),
]

LAUNCH_CATEGORIES = [
    # Consumer goods
    ("phones", "Smartphones", "goods", "fa-mobile-screen", "live"),
    ("solar-inverters", "Solar & Inverters", "goods", "fa-solar-panel", "live"),
    ("generators", "Generators", "goods", "fa-bolt", "live"),
    ("laptops", "Laptops", "goods", "fa-laptop", "live"),
    ("appliances", "Home Appliances", "goods", "fa-blender", "live"),
    # Service verticals (carried over from v1)
    ("internet-data", "Internet & 5G / Fibre", "service", "fa-wifi", "live"),
    ("online-learning", "Online Learning & Education", "service", "fa-graduation-cap", "live"),
]

SOURCES = [
    ("demo.nigeria", "Demo Nigerian Market Feed", "demo", "https://savesmi.com/demo", True,
     {"max_pages_per_day": 10, "delay_seconds": 0}),
    ("jumia.ng", "Jumia Nigeria (Affiliate Feed)", "feed", "https://www.jumia.com.ng", False,
     {
         "prefer_affiliate_feed": True, "respect_robots": True, "max_pages_per_day": 300, "delay_seconds": 2,
         "seed_urls": [
             {"url": "https://www.jumia.com.ng/smartphones/", "category_slug": "phones"},
             {"url": "https://www.jumia.com.ng/solar-inverters/", "category_slug": "solar-inverters"},
             {"url": "https://www.jumia.com.ng/laptops/", "category_slug": "laptops"},
         ],
     }),
    ("konga.ng", "Konga (Affiliate Feed)", "feed", "https://www.konga.com", False,
     {
         "prefer_affiliate_feed": True, "respect_robots": True, "max_pages_per_day": 300, "delay_seconds": 2,
         "seed_urls": [
             {"url": "https://www.konga.com/category/phones-tablets-5294", "category_slug": "phones"},
             {"url": "https://www.konga.com/category/generators-power-solutions-5297", "category_slug": "generators"},
         ],
     }),
    ("slot.ng", "Slot Systems", "marketplace", "https://slot.ng", False,
     {
         "respect_robots": True, "max_pages_per_day": 150, "delay_seconds": 3,
         "seed_urls": [{"url": "https://slot.ng/phones", "category_slug": "phones"}],
     }),
    ("kara.ng", "Kara Nigeria", "marketplace", "https://kara.com.ng", False,
     {
         "respect_robots": True, "max_pages_per_day": 150, "delay_seconds": 3,
         "seed_urls": [{"url": "https://kara.com.ng/solar-energy", "category_slug": "solar-inverters"}],
     }),
]


def seed() -> dict[str, int]:
    """Populate initial rows without overwriting existing user changes."""
    owner_email = get_settings().owner_email.lower()
    with tx() as conn:
        for k, v in DEFAULT_SETTINGS.items():
            conn.execute(
                "INSERT INTO settings (key, value, updated_by) VALUES (%s, %s, 'seed') "
                "ON CONFLICT (key) DO NOTHING",
                (k, Jsonb(v)),
            )

        conn.execute(
            "INSERT INTO policies (version, rules, active) VALUES (%s, %s, true) "
            "ON CONFLICT (version) DO NOTHING",
            (POLICY_VERSION, Jsonb(DEFAULT_POLICY)),
        )

        for (aid, name, div, role, tier, subs, budget, sched, status) in AGENTS:
            conn.execute(
                """
                INSERT INTO agent_registry (
                    agent_id, display_name, division, role, model_tier,
                    subscribes, budget_daily_usd, schedule, status
                ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (agent_id) DO NOTHING
                """,
                (aid, name, div, role, tier, subs, budget, sched, status),
            )

        conn.execute(
            """
            INSERT INTO reviewers (email, role, categories, max_risk, active, invited_by)
            VALUES (%s, 'owner', '{}', 100, true, 'system')
            ON CONFLICT (email) DO NOTHING
            """,
            (owner_email,),
        )

        for slug, name, vertical, icon, status in LAUNCH_CATEGORIES:
            conn.execute(
                """
                INSERT INTO categories (slug, name, vertical, icon, status, owner_agent)
                VALUES (%s, %s, %s, %s, %s, 'agent.product_manager')
                ON CONFLICT (slug) DO NOTHING
                """,
                (slug, name, vertical, icon, status),
            )

        for sid, name, kind, url, allowed, policy in SOURCES:
            conn.execute(
                """
                INSERT INTO sources (id, name, kind, base_url, allowed, crawl_policy)
                VALUES (%s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                """,
                (sid, name, kind, url, allowed, Jsonb(policy)),
            )

    return {
        "agents": len(AGENTS),
        "categories": len(LAUNCH_CATEGORIES),
        "sources": len(SOURCES),
    }
