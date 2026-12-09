-- Phase 3: consumer price alerts, affiliate click tracking, and Concierge logs.

CREATE TABLE IF NOT EXISTS price_alerts (
    id                TEXT PRIMARY KEY,
    product_id        TEXT NOT NULL REFERENCES products (id) ON DELETE CASCADE,
    channel           TEXT NOT NULL CHECK (channel IN ('whatsapp', 'email')),
    contact           TEXT NOT NULL,
    target_price_ngn  BIGINT NOT NULL CHECK (target_price_ngn > 0),
    ndpa_consent      BOOLEAN NOT NULL DEFAULT true,
    active            BOOLEAN NOT NULL DEFAULT true,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS price_alerts_product ON price_alerts (product_id) WHERE active;

CREATE TABLE IF NOT EXISTS affiliate_clicks (
    id               BIGSERIAL PRIMARY KEY,
    product_id       TEXT REFERENCES products (id) ON DELETE SET NULL,
    listing_id       TEXT REFERENCES listings (id) ON DELETE SET NULL,
    merchant         TEXT NOT NULL,
    destination_url  TEXT NOT NULL,
    referrer         TEXT,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS affiliate_clicks_time ON affiliate_clicks (created_at DESC);

CREATE TABLE IF NOT EXISTS concierge_logs (
    id           TEXT PRIMARY KEY,
    day          DATE NOT NULL DEFAULT (now() AT TIME ZONE 'Africa/Lagos')::date,
    question     TEXT NOT NULL,
    answer       TEXT NOT NULL,
    product_ids  TEXT[] NOT NULL DEFAULT '{}',
    tokens       INT NOT NULL DEFAULT 0,
    usd          NUMERIC(12, 6) NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS concierge_logs_day ON concierge_logs (day);
