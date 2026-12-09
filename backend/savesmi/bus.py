"""Event bus: Postgres outbox + optional Google Cloud Pub/Sub + local dispatcher."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable

import psycopg
from psycopg.types.json import Jsonb

from . import guardian
from .config import get_settings
from .db import tx
from .envelope import Envelope

log = logging.getLogger("savesmi.bus")

Handler = Callable[[psycopg.Connection, Envelope], list[Envelope] | None]

_handlers: dict[str, dict[str, Handler]] = {}  # message_type -> {agent_id: handler}
MAX_ATTEMPTS = 3


def subscribe(agent_id: str, message_type: str, handler: Handler) -> None:
    _handlers.setdefault(message_type, {})[agent_id] = handler


def clear_subscribers() -> None:
    _handlers.clear()


def active_policy_version(conn: psycopg.Connection) -> str:
    row = conn.execute("SELECT version FROM policies WHERE active = true LIMIT 1").fetchone()
    return row["version"] if row else "unset"


def publish(conn: psycopg.Connection, env: Envelope) -> Envelope:
    """Validate, check with the Guardian, and persist a message to the append-only log."""
    if env.policy_version == "unset":
        env = env.model_copy(update={"policy_version": active_policy_version(conn)})

    try:
        guardian.check_publish(conn, env)
    except guardian.GuardianBlock as exc:
        # Still record blocked attempts in the audit log so nothing disappears silently.
        conn.execute(
            """
            INSERT INTO messages (
                id, type, from_agent, to_agents, correlation_id, causation_id,
                priority, payload, cost_tokens, cost_usd, policy_version, status, last_error
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'blocked', %s)
            """,
            (
                env.id, env.type, env.from_agent, env.to, env.correlation_id, env.causation_id,
                env.priority, Jsonb(env.payload), env.cost.tokens, env.cost.usd,
                env.policy_version, str(exc),
            ),
        )
        guardian.alert(conn, "block", exc.rule, exc.detail, env.from_agent, env.id)
        raise

    conn.execute(
        """
        INSERT INTO messages (
            id, type, from_agent, to_agents, correlation_id, causation_id,
            priority, payload, cost_tokens, cost_usd, policy_version, status
        ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'pending')
        ON CONFLICT (id) DO NOTHING
        """,
        (
            env.id, env.type, env.from_agent, env.to, env.correlation_id, env.causation_id,
            env.priority, Jsonb(env.payload), env.cost.tokens, env.cost.usd, env.policy_version,
        ),
    )

    if env.cost.usd > 0 or env.cost.tokens > 0:
        guardian.record_spend(
            conn, env.from_agent, env.cost.usd, tokens=env.cost.tokens, message_id=env.id
        )

    if get_settings().bus_backend == "pubsub":
        _publish_to_pubsub(env)

    return env


def _publish_to_pubsub(env: Envelope) -> None:
    """Best-effort publish to Google Cloud Pub/Sub; Postgres remains the durable outbox."""
    settings = get_settings()
    if not settings.gcp_project:
        log.warning("BUS_BACKEND=pubsub but GCP_PROJECT is unset; skipping Pub/Sub publish")
        return
    from google.cloud import pubsub_v1

    client = pubsub_v1.PublisherClient()
    topic = client.topic_path(settings.gcp_project, settings.pubsub_topic)
    data = json.dumps(env.to_wire()).encode("utf-8")
    client.publish(topic, data, type=env.type, from_agent=env.from_agent).result(timeout=10)


def deliver_one(conn: psycopg.Connection, env: Envelope) -> int:
    """Deliver a single envelope to all registered handlers for its type. Returns handler count."""
    targets = _handlers.get(env.type, {})
    ran = 0
    for agent_id, handler in targets.items():
        if env.to and agent_id not in env.to:
            continue
        try:
            guardian.check_agent_can_act(conn, agent_id)
        except guardian.GuardianBlock as exc:
            guardian.alert(conn, "warning", exc.rule, f"Skipped delivery of {env.id}: {exc.detail}",
                           agent_id, env.id)
            continue

        produced = handler(conn, env) or []
        conn.execute(
            "UPDATE agent_registry SET last_run_at = now(), last_error = NULL, updated_at = now() "
            "WHERE agent_id = %s",
            (agent_id,),
        )
        for out in produced:
            publish(conn, out)
        ran += 1
    return ran


def drain_local(max_messages: int = 50) -> int:
    """Process pending messages from the Postgres outbox until empty (or max_messages)."""
    processed = 0
    while processed < max_messages:
        with tx() as conn:
            row = conn.execute(
                """
                SELECT * FROM messages
                WHERE status IN ('pending', 'failed') AND attempts < %s
                ORDER BY created_at ASC
                LIMIT 1
                FOR UPDATE SKIP LOCKED
                """,
                (MAX_ATTEMPTS,),
            ).fetchone()
            if row is None:
                break

            env = Envelope(
                id=row["id"],
                type=row["type"],
                **{"from": row["from_agent"]},
                to=row["to_agents"] or [],
                correlation_id=row["correlation_id"],
                causation_id=row["causation_id"],
                created_at=row["created_at"],
                priority=row["priority"],
                payload=row["payload"] or {},
                cost={"tokens": row["cost_tokens"], "usd": float(row["cost_usd"])},
                policy_version=row["policy_version"],
            )

            try:
                deliver_one(conn, env)
                conn.execute(
                    "UPDATE messages SET status = 'delivered', attempts = attempts + 1, "
                    "delivered_at = now(), last_error = NULL WHERE id = %s",
                    (env.id,),
                )
            except Exception as exc:
                attempts = row["attempts"] + 1
                next_status = "dead" if attempts >= MAX_ATTEMPTS else "failed"
                conn.execute(
                    "UPDATE messages SET status = %s, attempts = %s, last_error = %s WHERE id = %s",
                    (next_status, attempts, str(exc)[:500], env.id),
                )
                if next_status == "dead":
                    guardian.alert(
                        conn, "incident", "bus.dead_letter",
                        f"Message {env.id} ({env.type}) failed {attempts}x: {exc}",
                        env.from_agent, env.id,
                    )
        processed += 1
    return processed
