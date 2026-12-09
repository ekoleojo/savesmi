-- Phase 2: Macro & FX snapshots and Marketing Agent campaign plans.

CREATE TABLE IF NOT EXISTS macro_snapshots (
    id                TEXT PRIMARY KEY,
    day               DATE NOT NULL UNIQUE,
    usd_ngn_official  NUMERIC(12, 2) NOT NULL,
    usd_ngn_parallel  NUMERIC(12, 2),
    pct_change_7d     NUMERIC(6, 2) NOT NULL DEFAULT 0,
    notes             TEXT,
    evidence          JSONB NOT NULL DEFAULT '[]',
    captured_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS campaigns (
    id            TEXT PRIMARY KEY,
    proposal_id   TEXT REFERENCES proposals (id) ON DELETE SET NULL,
    product_id    TEXT REFERENCES products (id) ON DELETE SET NULL,
    title         TEXT NOT NULL,
    category_slug TEXT,
    channels      TEXT[] NOT NULL DEFAULT '{}',
    budget_ngn    BIGINT NOT NULL DEFAULT 0 CHECK (budget_ngn >= 0),
    timing_note   TEXT,
    copy_drafts   JSONB NOT NULL DEFAULT '{}',
    status        TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'approved', 'live', 'paused', 'completed')),
    created_by    TEXT NOT NULL DEFAULT 'agent.marketing',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS campaigns_created ON campaigns (created_at DESC);
