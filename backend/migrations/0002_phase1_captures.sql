-- Phase 1: raw_captures for SHA-256 change detection & per-source daily crawl caps.

CREATE TABLE IF NOT EXISTS raw_captures (
    id              TEXT PRIMARY KEY,
    source_id       TEXT NOT NULL REFERENCES sources (id),
    url             TEXT NOT NULL,
    day             DATE NOT NULL DEFAULT (now() AT TIME ZONE 'Africa/Lagos')::date,
    content_hash    TEXT NOT NULL,
    http_status     INT,
    item_count      INT NOT NULL DEFAULT 0,
    gcs_path        TEXT,
    changed         BOOLEAN NOT NULL DEFAULT true,
    captured_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS raw_captures_source_day ON raw_captures (source_id, day);
CREATE INDEX IF NOT EXISTS raw_captures_url_time ON raw_captures (url, captured_at DESC);
