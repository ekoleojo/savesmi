"""Mission Control API, internal Pub/Sub push endpoint, and Telegram webhook."""

from __future__ import annotations

import base64
import json
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from . import agents, bus, guardian, ledger, llm, nightly, telegram
from .auth import get_principal, require_owner
from .config import get_settings
from .db import close_pool, migrate, tx
from .envelope import Envelope
from .ledger import Principal
from .scouts.search import run_search_scout
from .seed import seed


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject|changes)$")
    reason: str | None = Field(default=None, max_length=1000)
    edits: dict[str, Any] = Field(default_factory=dict)


class AgentPatch(BaseModel):
    status: str | None = Field(default=None, pattern="^(active|paused|disabled)$")
    budget_daily_usd: float | None = Field(default=None, ge=0, le=50)


class SourcePatch(BaseModel):
    allowed: bool


class KillSwitchIn(BaseModel):
    enabled: bool
    reason: str | None = Field(default=None, max_length=300)


class ReviewerIn(BaseModel):
    email: str = Field(min_length=5, max_length=200)
    role: str = Field(pattern="^(category_reviewer|marketing_reviewer|observer)$")
    categories: list[str] = Field(default_factory=list)
    max_risk: int = Field(default=60, ge=0, le=100)
    telegram_user_id: int | None = None


class DemoRunIn(BaseModel):
    sample_index: int = Field(default=0, ge=0, le=20)



@asynccontextmanager
async def lifespan(_: FastAPI):
    migrate()
    seed()
    agents.register_all()
    yield
    close_pool()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Savesmi Agent Platform", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    from .public_api import router as public_router

    app.include_router(public_router)

    @app.get("/health")
    def health() -> dict[str, Any]:
        with tx() as conn:
            conn.execute("SELECT 1")
            ks = bool(guardian.get_setting(conn, "kill_switch"))
        return {"ok": True, "env": settings.env, "kill_switch": ks}

    @app.get("/api/me")
    def me(principal: Principal = Depends(get_principal)) -> dict[str, Any]:
        return {
            "email": principal.email,
            "role": principal.role,
            "categories": list(principal.categories),
            "max_risk": principal.max_risk,
        }

    @app.get("/api/overview")
    def overview(principal: Principal = Depends(get_principal)) -> dict[str, Any]:
        with tx() as conn:
            counts = {
                r["state"]: r["n"]
                for r in conn.execute("SELECT state, COUNT(*) AS n FROM proposals GROUP BY state").fetchall()
            }
            live_products = conn.execute("SELECT COUNT(*) AS n FROM products WHERE status = 'live'").fetchone()["n"]
            active_agents = conn.execute(
                "SELECT COUNT(*) AS n FROM agent_registry WHERE status = 'active'"
            ).fetchone()["n"]
            total_agents = conn.execute("SELECT COUNT(*) AS n FROM agent_registry").fetchone()["n"]
            spent = guardian.spend_today(conn)
            ceiling = float(guardian.get_setting(conn, "global_daily_budget_usd"))
            ks = bool(guardian.get_setting(conn, "kill_switch"))
            props_today = guardian.proposals_today(conn)
            max_props = int(guardian.get_setting(conn, "max_proposals_per_day"))
            ai_today = guardian.ai_calls_today(conn)
            max_ai = int(guardian.get_setting(conn, "max_ai_calls_per_day"))
            alerts = conn.execute(
                "SELECT id, severity, agent_id, rule, detail, created_at "
                "FROM guardian_events ORDER BY created_at DESC LIMIT 10"
            ).fetchall()
            policy = conn.execute("SELECT version, rules FROM policies WHERE active = true LIMIT 1").fetchone()
        return {
            "principal": {"email": principal.email, "role": principal.role},
            "kpis": {
                "awaiting_decision": counts.get("awaiting_founder", 0),
                "published_managed": counts.get("managed", 0) + counts.get("published", 0),
                "live_products": live_products,
                "active_agents": active_agents,
                "total_agents": total_agents,
            },
            "budget": {
                "kill_switch": ks,
                "spend_today_usd": round(spent, 4),
                "daily_ceiling_usd": ceiling,
                "proposals_today": props_today,
                "max_proposals_per_day": max_props,
                "ai_calls_today": ai_today,
                "max_ai_calls_per_day": max_ai,
            },
            "policy_version": policy["version"] if policy else "unset",
            "guardian_alerts": alerts,
        }

    # --- Proposals & Approval Inbox ---

    @app.get("/api/proposals")
    def list_proposals(
        state: str | None = None,
        limit: int = 50,
        principal: Principal = Depends(get_principal),
    ) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 100))
        with tx() as conn:
            if state:
                rows = conn.execute(
                    "SELECT * FROM proposals WHERE state = %s ORDER BY updated_at DESC LIMIT %s",
                    (state, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM proposals ORDER BY updated_at DESC LIMIT %s", (limit,)
                ).fetchall()
            pids = [r["id"] for r in rows]
            assessments_by_pid: dict[str, list[dict]] = {pid: [] for pid in pids}
            if pids:
                for a in conn.execute(
                    "SELECT proposal_id, agent_id, kind, result, confidence, created_at "
                    "FROM assessments WHERE proposal_id = ANY(%s) ORDER BY created_at ASC",
                    (pids,),
                ).fetchall():
                    assessments_by_pid[a["proposal_id"]].append(a)
        for r in rows:
            r["assessments"] = assessments_by_pid.get(r["id"], [])
            r["can_decide"] = ledger.can_decide(principal, r)
        return rows

    @app.get("/api/proposals/{proposal_id}")
    def get_proposal(proposal_id: str, principal: Principal = Depends(get_principal)) -> dict[str, Any]:
        with tx() as conn:
            prop = conn.execute("SELECT * FROM proposals WHERE id = %s", (proposal_id,)).fetchone()
            if not prop:
                raise HTTPException(status_code=404, detail="Proposal not found")
            prop["assessments"] = conn.execute(
                "SELECT * FROM assessments WHERE proposal_id = %s ORDER BY created_at ASC", (proposal_id,)
            ).fetchall()
            prop["events"] = conn.execute(
                "SELECT * FROM proposal_events WHERE proposal_id = %s ORDER BY created_at ASC", (proposal_id,)
            ).fetchall()
            prop["decisions"] = conn.execute(
                "SELECT * FROM decisions WHERE proposal_id = %s ORDER BY decided_at ASC", (proposal_id,)
            ).fetchall()
            prop["messages"] = conn.execute(
                "SELECT id, type, from_agent, to_agents, priority, payload, status, created_at "
                "FROM messages WHERE correlation_id = %s ORDER BY created_at ASC",
                (proposal_id,),
            ).fetchall()
            prop["can_decide"] = ledger.can_decide(principal, prop)
        return prop

    @app.post("/api/proposals/{proposal_id}/decision")
    def decide_proposal(
        proposal_id: str,
        body: DecisionIn,
        principal: Principal = Depends(get_principal),
    ) -> dict[str, Any]:
        with tx() as conn:
            try:
                new_state = ledger.record_decision(
                    conn, proposal_id, principal, body.decision,
                    channel="web", reason=body.reason, edits=body.edits,
                )
            except ledger.NotAuthorised as exc:
                raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc))
            except ledger.InvalidTransition as exc:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))

            # Publish decision.made so Product Manager can publish approved products.
            try:
                bus.publish(
                    conn,
                    Envelope(
                        type="decision.made",
                        **{"from": "agent.chief_of_staff"},
                        to=["agent.product_manager"],
                        correlation_id=proposal_id,
                        payload={
                            "proposal_id": proposal_id,
                            "decision": body.decision,
                            "decided_by": principal.email,
                            "reason": body.reason,
                        },
                    ),
                )
            except guardian.GuardianBlock:
                # Decision is already recorded; publishing will run once kill switch / pause is lifted.
                pass

        if settings.bus_backend == "local":
            bus.drain_local()

        with tx() as conn:
            final_state = conn.execute(
                "SELECT state FROM proposals WHERE id = %s", (proposal_id,)
            ).fetchone()["state"]
        return {"proposal_id": proposal_id, "decision": body.decision, "state": final_state}

    # --- Agents Floor ---

    @app.get("/api/agents")
    def list_agents(_: Principal = Depends(get_principal)) -> list[dict[str, Any]]:
        with tx() as conn:
            rows = conn.execute(
                "SELECT * FROM agent_registry ORDER BY division, agent_id"
            ).fetchall()
            for r in rows:
                r["spend_today_usd"] = round(guardian.spend_today(conn, r["agent_id"]), 4)
        return rows

    @app.patch("/api/agents/{agent_id}")
    def patch_agent(
        agent_id: str,
        body: AgentPatch,
        owner: Principal = Depends(require_owner),
    ) -> dict[str, Any]:
        with tx() as conn:
            row = conn.execute("SELECT * FROM agent_registry WHERE agent_id = %s", (agent_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Agent not found")
            if body.status is not None:
                conn.execute(
                    "UPDATE agent_registry SET status = %s, updated_at = now() WHERE agent_id = %s",
                    (body.status, agent_id),
                )
                guardian.alert(conn, "info", "agent.status_changed",
                               f"{agent_id} set to {body.status} by {owner.email}", agent_id)
            if body.budget_daily_usd is not None:
                conn.execute(
                    "UPDATE agent_registry SET budget_daily_usd = %s, updated_at = now() WHERE agent_id = %s",
                    (body.budget_daily_usd, agent_id),
                )
            updated = conn.execute("SELECT * FROM agent_registry WHERE agent_id = %s", (agent_id,)).fetchone()
        return updated

    # --- Messages / Audit log ---

    @app.get("/api/messages")
    def list_messages(
        correlation_id: str | None = None,
        limit: int = 50,
        _: Principal = Depends(get_principal),
    ) -> list[dict[str, Any]]:
        limit = max(1, min(limit, 200))
        with tx() as conn:
            if correlation_id:
                return conn.execute(
                    "SELECT * FROM messages WHERE correlation_id = %s ORDER BY created_at ASC LIMIT %s",
                    (correlation_id, limit),
                ).fetchall()
            return conn.execute(
                "SELECT * FROM messages ORDER BY created_at DESC LIMIT %s", (limit,)
            ).fetchall()

    # --- Guardian & Governance ---

    @app.post("/api/guardian/kill-switch")
    def set_kill_switch(body: KillSwitchIn, owner: Principal = Depends(require_owner)) -> dict[str, Any]:
        with tx() as conn:
            guardian.set_setting(conn, "kill_switch", body.enabled, owner.email)
            guardian.alert(
                conn,
                "incident" if body.enabled else "info",
                "kill_switch",
                f"Kill switch {'ENGAGED' if body.enabled else 'RELEASED'} by {owner.email}"
                + (f": {body.reason}" if body.reason else ""),
            )
        return {"kill_switch": body.enabled}

    @app.get("/api/products")
    def list_products(_: Principal = Depends(get_principal)) -> list[dict[str, Any]]:
        with tx() as conn:
            return conn.execute(
                """
                SELECT p.id, p.canonical_name, p.brand, p.category_slug, p.status, p.demo, p.created_at,
                       COUNT(l.id) AS listing_count,
                       MIN(pp.price_ngn) AS min_price_ngn,
                       MAX(pp.price_ngn) AS max_price_ngn
                FROM products p
                LEFT JOIN listings l ON l.product_id = p.id
                LEFT JOIN price_points pp ON pp.listing_id = l.id
                GROUP BY p.id
                ORDER BY p.created_at DESC
                LIMIT 100
                """
            ).fetchall()

    # --- Reviewers ---

    @app.get("/api/reviewers")
    def list_reviewers(_: Principal = Depends(require_owner)) -> list[dict[str, Any]]:
        with tx() as conn:
            return conn.execute(
                "SELECT email, role, categories, max_risk, telegram_user_id, active, created_at "
                "FROM reviewers ORDER BY created_at ASC"
            ).fetchall()

    @app.post("/api/reviewers")
    def upsert_reviewer(body: ReviewerIn, owner: Principal = Depends(require_owner)) -> dict[str, Any]:
        with tx() as conn:
            conn.execute(
                """
                INSERT INTO reviewers (email, role, categories, max_risk, telegram_user_id, active, invited_by)
                VALUES (%s, %s, %s, %s, %s, true, %s)
                ON CONFLICT (email) DO UPDATE SET
                    role = EXCLUDED.role,
                    categories = EXCLUDED.categories,
                    max_risk = EXCLUDED.max_risk,
                    telegram_user_id = EXCLUDED.telegram_user_id,
                    active = true
                """,
                (body.email.lower(), body.role, body.categories, body.max_risk, body.telegram_user_id, owner.email),
            )
            return conn.execute("SELECT * FROM reviewers WHERE email = %s", (body.email.lower(),)).fetchone()

    # --- Phase 0 Demo Round-Trip Trigger ---

    @app.post("/api/runs/demo")
    def trigger_demo(body: DemoRunIn = DemoRunIn(), owner: Principal = Depends(require_owner)) -> dict[str, Any]:
        with tx() as conn:
            try:
                info = agents.run_demo_round_trip(conn, index=body.sample_index)
            except guardian.GuardianBlock as exc:
                raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=str(exc))
        delivered = bus.drain_local() if settings.bus_backend == "local" else 0
        return {**info, "messages_delivered": delivered}

    # --- Phase 1: Sources allowlist, Nightly Batch, Search Scout & Telegram Digest ---

    @app.get("/api/sources")
    def list_sources(_: Principal = Depends(get_principal)) -> list[dict[str, Any]]:
        with tx() as conn:
            return conn.execute(
                """
                SELECT s.*,
                       (SELECT COUNT(*) FROM raw_captures rc
                        WHERE rc.source_id = s.id AND rc.day = (now() AT TIME ZONE 'Africa/Lagos')::date) AS pages_today
                FROM sources s
                ORDER BY s.allowed DESC, s.id ASC
                """
            ).fetchall()

    @app.patch("/api/sources/{source_id}")
    def patch_source(source_id: str, body: SourcePatch, owner: Principal = Depends(require_owner)) -> dict[str, Any]:
        with tx() as conn:
            row = conn.execute("SELECT id FROM sources WHERE id = %s", (source_id,)).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Source not found")
            conn.execute("UPDATE sources SET allowed = %s WHERE id = %s", (body.allowed, source_id))
            guardian.alert(
                conn, "info", "source.allowlist",
                f"Source {source_id} {'ALLOW-LISTED' if body.allowed else 'DISABLED'} by {owner.email}",
            )
            return conn.execute("SELECT * FROM sources WHERE id = %s", (source_id,)).fetchone()

    @app.post("/api/runs/nightly")
    def trigger_nightly(_: Principal = Depends(require_owner)) -> dict[str, Any]:
        return nightly.run_nightly_pipeline(send_telegram=True)

    @app.post("/api/runs/search-scout")
    def trigger_search_scout(_: Principal = Depends(require_owner)) -> dict[str, Any]:
        with tx() as conn:
            try:
                res = run_search_scout(conn)
            except guardian.GuardianBlock as exc:
                raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=str(exc))
        delivered = bus.drain_local() if settings.bus_backend == "local" else 0
        return {**res, "messages_delivered": delivered}

    @app.post("/api/telegram/digest")
    def trigger_digest(_: Principal = Depends(require_owner)) -> dict[str, Any]:
        with tx() as conn:
            return telegram.send_digest(conn)

    # --- Phase 2: Trend Radar, Macro & FX, Campaigns, On-demand Analyst ---

    @app.get("/api/trends")
    def get_trends(_: Principal = Depends(get_principal)) -> dict[str, Any]:
        from .scouts.macro import latest_macro

        with tx() as conn:
            macro = latest_macro(conn)
            signals = conn.execute(
                "SELECT id, kind, entity_key, title, category_hint, strength, region, detected_by, created_at "
                "FROM signals ORDER BY created_at DESC LIMIT 50"
            ).fetchall()
            by_category = conn.execute(
                "SELECT COALESCE(category_hint, 'other') AS category, COUNT(*) AS count, "
                "ROUND(AVG(strength), 1) AS avg_strength "
                "FROM signals WHERE created_at > now() - interval '14 days' "
                "GROUP BY 1 ORDER BY count DESC, avg_strength DESC"
            ).fetchall()
        return {"macro": macro, "signals": signals, "by_category": by_category}

    @app.get("/api/campaigns")
    def list_campaigns(_: Principal = Depends(get_principal)) -> list[dict[str, Any]]:
        with tx() as conn:
            return conn.execute(
                "SELECT * FROM campaigns ORDER BY created_at DESC LIMIT 50"
            ).fetchall()

    @app.post("/api/runs/macro-scout")
    def trigger_macro_scout(_: Principal = Depends(require_owner)) -> dict[str, Any]:
        from .scouts.macro import run_macro_scout

        with tx() as conn:
            try:
                res = run_macro_scout(conn)
            except guardian.GuardianBlock as exc:
                raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=str(exc))
        if settings.bus_backend == "local":
            bus.drain_local()
        return res

    @app.post("/api/proposals/{proposal_id}/analyse")
    def trigger_analyse(
        proposal_id: str,
        force_ai: bool = True,
        _: Principal = Depends(require_owner),
    ) -> dict[str, Any]:
        from .intelligence import analyse_proposal

        with tx() as conn:
            try:
                out = analyse_proposal(conn, proposal_id, force_ai=force_ai)
            except guardian.GuardianBlock as exc:
                raise HTTPException(status_code=status.HTTP_423_LOCKED, detail=str(exc))
            except ValueError as exc:
                raise HTTPException(status_code=404, detail=str(exc))
        return {"proposal_id": proposal_id, **out["result"]}

    # --- Internal Pub/Sub push endpoint (for Cloud Run deployment) ---

    @app.post("/api/internal/pubsub")
    async def pubsub_push(request: Request) -> dict[str, Any]:
        body = await request.json()
        raw = body.get("message", {}).get("data")
        if not raw:
            raise HTTPException(status_code=400, detail="Missing Pub/Sub message.data")
        decoded = json.loads(base64.b64decode(raw).decode("utf-8"))
        env = Envelope.model_validate(decoded)
        with tx() as conn:
            ran = bus.deliver_one(conn, env)
        return {"ok": True, "id": env.id, "handlers_ran": ran}

    # --- Telegram webhook ---

    @app.post("/api/webhooks/telegram")
    async def telegram_webhook(request: Request) -> dict[str, Any]:
        update = await request.json()
        with tx() as conn:
            res = telegram.handle_update(conn, update)
        if settings.bus_backend == "local":
            bus.drain_local()
        telegram.reply_to_update(update, res)
        return res

    return app


app = create_app()
