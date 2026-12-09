-- Affiliates & Referral Manager: branded short slugs, custom CTAs, and click source attribution.

ALTER TABLE listings ADD COLUMN IF NOT EXISTS short_slug TEXT UNIQUE;
ALTER TABLE listings ADD COLUMN IF NOT EXISTS cta_label TEXT;
ALTER TABLE listings ADD COLUMN IF NOT EXISTS commission_note TEXT;

ALTER TABLE affiliate_clicks ADD COLUMN IF NOT EXISTS source TEXT NOT NULL DEFAULT 'web';
CREATE INDEX IF NOT EXISTS affiliate_clicks_listing ON affiliate_clicks (listing_id, created_at DESC);
