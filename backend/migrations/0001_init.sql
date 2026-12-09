-- Savesmi Phase 0 schema: agent organisation, communication, governance, catalogue core.
-- Runs on any Postgres 15+ with the pgvector extension (Neon, Cloud SQL, local docker).

CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------------------
-- Governance
-- ---------------------------------------------------------------------------

CREATE TABLE settings (
    key         TEXT PRIMARY KEY,
    value       JSONB NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by  TEXT NOT NULL DEFAULT 'system'
);

CREATE TABLE policies (
    version     TEXT PRIMARY KEY,
    rules       JSONB NOT NULL,
    active      BOOLEAN NOT NULL DEFAULT false,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX policies_one_active ON policies (active) WHERE active;

CREATE TABLE agent_registry (
    agent_id          TEXT PRIMARY KEY,
    display_name      TEXT NOT NULL,
    division          TEXT NOT NULL,
    role              TEXT NOT NULL,
    version           TEXT NOT NULL DEFAULT '0.1.0',
    model_tier        TEXT NOT NULL DEFAULT 'none' CHECK (model_tier IN ('none', 'fast', 'strong')),
    subscribes        TEXT[] NOT NULL DEFAULT '{}',
    budget_daily_usd  NUMERIC(10, 4) NOT NULL DEFAULT 0,
    autonomy          JSONB NOT NULL DEFAULT '{}',
    schedule          TEXT,
    status            TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'disabled')),
    last_run_at       TIMESTAMPTZ,
    last_error        TEXT,
    updated_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE reviewers (
    email             TEXT PRIMARY KEY,
    role              TEXT NOT NULL CHECK (role IN ('owner', 'category_reviewer', 'marketing_reviewer', 'observer')),
    categories        TEXT[] NOT NULL DEFAULT '{}',
    max_risk          INT NOT NULL DEFAULT 0 CHECK (max_risk BETWEEN 0 AND 100),
    telegram_user_id  BIGINT UNIQUE,
    active            BOOLEAN NOT NULL DEFAULT true,
    invited_by        TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------------------
-- Communication: append-only message log (also the local outbox)
-- ---------------------------------------------------------------------------

CREATE TABLE messages (
    id               TEXT PRIMARY KEY,
    type             TEXT NOT NULL,
    from_agent       TEXT NOT NULL,
    to_agents        TEXT[] NOT NULL DEFAULT '{}',
    correlation_id   TEXT,
    causation_id     TEXT,
    priority         TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'high', 'urgent')),
    payload          JSONB NOT NULL,
    cost_tokens      INT NOT NULL DEFAULT 0,
    cost_usd         NUMERIC(12, 6) NOT NULL DEFAULT 0,
    policy_version   TEXT NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    status           TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'delivered', 'failed', 'dead', 'blocked')),
    attempts         INT NOT NULL DEFAULT 0,
    delivered_at     TIMESTAMPTZ,
    last_error       TEXT
);
CREATE INDEX messages_pending ON messages (created_at) WHERE status IN ('pending', 'failed');
CREATE INDEX messages_correlation ON messages (correlation_id, created_at);
CREATE INDEX messages_type_time ON messages (type, created_at DESC);

CREATE TABLE tasks (
    id              TEXT PRIMARY KEY,
    type            TEXT NOT NULL,
    owner_agent     TEXT NOT NULL REFERENCES agent_registry (agent_id),
    state           TEXT NOT NULL DEFAULT 'queued' CHECK (state IN ('queued', 'running', 'done', 'failed', 'dead', 'deferred')),
    priority        INT NOT NULL DEFAULT 50,
    correlation_id  TEXT,
    payload         JSONB NOT NULL DEFAULT '{}',
    attempts        INT NOT NULL DEFAULT 0,
    run_after       TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_error      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX tasks_queue ON tasks (owner_agent, state, run_after);

-- Every AI call / costed action lands here; the Guardian sums it per day.
CREATE TABLE spend_ledger (
    id          BIGSERIAL PRIMARY KEY,
    agent_id    TEXT NOT NULL,
    day         DATE NOT NULL DEFAULT (now() AT TIME ZONE 'Africa/Lagos')::date,
    model       TEXT,
    tokens      INT NOT NULL DEFAULT 0,
    usd         NUMERIC(12, 6) NOT NULL DEFAULT 0,
    message_id  TEXT,
    note        TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX spend_ledger_day ON spend_ledger (day, agent_id);

CREATE TABLE guardian_events (
    id          BIGSERIAL PRIMARY KEY,
    severity    TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'block', 'incident')),
    agent_id    TEXT,
    rule        TEXT NOT NULL,
    detail      TEXT NOT NULL,
    message_id  TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX guardian_events_time ON guardian_events (created_at DESC);

-- ---------------------------------------------------------------------------
-- Market intelligence + catalogue
-- ---------------------------------------------------------------------------

CREATE TABLE sources (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    kind          TEXT NOT NULL CHECK (kind IN ('marketplace', 'social', 'search', 'macro', 'feed', 'demo')),
    base_url      TEXT,
    allowed       BOOLEAN NOT NULL DEFAULT false,
    crawl_policy  JSONB NOT NULL DEFAULT '{}',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE signals (
    id            TEXT PRIMARY KEY,
    kind          TEXT NOT NULL CHECK (kind IN ('listing', 'buzz', 'search', 'fx', 'price_drop')),
    entity_key    TEXT NOT NULL,
    title         TEXT NOT NULL,
    category_hint TEXT,
    strength      NUMERIC(5, 2) NOT NULL DEFAULT 0,
    region        TEXT,
    data          JSONB NOT NULL DEFAULT '{}',
    evidence      JSONB NOT NULL DEFAULT '[]',
    detected_by   TEXT NOT NULL,
    message_id    TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX signals_entity ON signals (entity_key, created_at DESC);

CREATE TABLE categories (
    slug        TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    parent_slug TEXT REFERENCES categories (slug),
    vertical    TEXT NOT NULL CHECK (vertical IN ('goods', 'service')),
    icon        TEXT,
    status      TEXT NOT NULL DEFAULT 'proposed' CHECK (status IN ('proposed', 'live', 'retired')),
    owner_agent TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE products (
    id              TEXT PRIMARY KEY,
    entity_key      TEXT NOT NULL UNIQUE,
    canonical_name  TEXT NOT NULL,
    brand           TEXT,
    model           TEXT,
    category_slug   TEXT REFERENCES categories (slug),
    specs           JSONB NOT NULL DEFAULT '{}',
    embedding       vector(768),
    status          TEXT NOT NULL DEFAULT 'live' CHECK (status IN ('live', 'paused', 'retired')),
    owner_agent     TEXT,
    proposal_id     TEXT,
    demo            BOOLEAN NOT NULL DEFAULT false,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE listings (
    id             TEXT PRIMARY KEY,
    product_id     TEXT NOT NULL REFERENCES products (id) ON DELETE CASCADE,
    merchant       TEXT NOT NULL,
    url            TEXT NOT NULL,
    affiliate_url  TEXT,
    condition      TEXT,
    warranty       TEXT,
    in_stock       BOOLEAN,
    tier           TEXT NOT NULL DEFAULT 'warm' CHECK (tier IN ('hot', 'warm', 'cold')),
    last_seen      TIMESTAMPTZ,
    UNIQUE (product_id, url)
);

CREATE TABLE price_points (
    listing_id   TEXT NOT NULL REFERENCES listings (id) ON DELETE CASCADE,
    day          DATE NOT NULL,
    price_ngn    BIGINT NOT NULL CHECK (price_ngn > 0),
    captured_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (listing_id, day)   -- Budget Mode: one price per listing per day
);

-- ---------------------------------------------------------------------------
-- Proposal lifecycle (the heart of the system)
-- ---------------------------------------------------------------------------

CREATE SEQUENCE proposal_seq START 1001;

CREATE TABLE proposals (
    id             TEXT PRIMARY KEY DEFAULT ('P-' || nextval('proposal_seq')),
    type           TEXT NOT NULL CHECK (type IN ('new_product', 'new_category', 'update', 'merge', 'retire', 'campaign')),
    title          TEXT NOT NULL,
    entity_key     TEXT,
    category_slug  TEXT,
    payload        JSONB NOT NULL DEFAULT '{}',
    state          TEXT NOT NULL DEFAULT 'detected',
    risk_score     INT NOT NULL DEFAULT 50 CHECK (risk_score BETWEEN 0 AND 100),
    scores         JSONB NOT NULL DEFAULT '{}',
    created_by     TEXT NOT NULL,
    assigned_to    TEXT,
    demo           BOOLEAN NOT NULL DEFAULT false,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX proposals_state ON proposals (state, updated_at DESC);
-- Only one open proposal per entity at a time (prevents duplicate drafts).
CREATE UNIQUE INDEX proposals_open_entity ON proposals (type, entity_key)
    WHERE state NOT IN ('rejected', 'auto_rejected', 'retired', 'published', 'managed');

CREATE TABLE proposal_events (
    id           BIGSERIAL PRIMARY KEY,
    proposal_id  TEXT NOT NULL REFERENCES proposals (id) ON DELETE CASCADE,
    from_state   TEXT,
    to_state     TEXT NOT NULL,
    actor        TEXT NOT NULL,
    note         TEXT,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX proposal_events_proposal ON proposal_events (proposal_id, created_at);

CREATE TABLE assessments (
    id           BIGSERIAL PRIMARY KEY,
    proposal_id  TEXT NOT NULL REFERENCES proposals (id) ON DELETE CASCADE,
    agent_id     TEXT NOT NULL,
    kind         TEXT NOT NULL CHECK (kind IN ('approval', 'forecast', 'marketing')),
    result       JSONB NOT NULL,
    confidence   NUMERIC(4, 3),
    cost_usd     NUMERIC(12, 6) NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE decisions (
    id           BIGSERIAL PRIMARY KEY,
    proposal_id  TEXT NOT NULL REFERENCES proposals (id) ON DELETE CASCADE,
    decided_by   TEXT NOT NULL,
    channel      TEXT NOT NULL DEFAULT 'web' CHECK (channel IN ('web', 'telegram', 'autonomy')),
    decision     TEXT NOT NULL CHECK (decision IN ('approve', 'reject', 'changes')),
    edits        JSONB NOT NULL DEFAULT '{}',
    reason       TEXT,
    decided_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
