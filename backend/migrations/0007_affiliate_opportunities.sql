-- Affiliate Scout: discovered Nigerian & diaspora referral/affiliate opportunities.

CREATE TABLE IF NOT EXISTS affiliate_opportunities (
    id                  TEXT PRIMARY KEY,
    slug                TEXT NOT NULL UNIQUE,
    brand               TEXT NOT NULL,
    program_name        TEXT NOT NULL,
    category_slug       TEXT,
    signup_url          TEXT NOT NULL,
    commission_summary  TEXT NOT NULL,
    payout_currency     TEXT NOT NULL DEFAULT 'NGN',
    payout_type         TEXT NOT NULL DEFAULT 'one_time',
    fit_score           INT NOT NULL DEFAULT 70 CHECK (fit_score BETWEEN 0 AND 100),
    reasoning           TEXT,
    source_url          TEXT,
    status              TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new', 'applied', 'active', 'dismissed')),
    listing_id          TEXT REFERENCES listings (id) ON DELETE SET NULL,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS aff_opp_status_score ON affiliate_opportunities (status, fit_score DESC);
