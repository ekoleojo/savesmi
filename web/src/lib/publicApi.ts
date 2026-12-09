export interface PublicCategory {
  slug: string;
  name: string;
  vertical: "goods" | "service";
  icon: string | null;
  product_count: number;
}

export interface PublicProduct {
  id: string;
  canonical_name: string;
  brand: string | null;
  model: string | null;
  category_slug: string | null;
  category_name: string | null;
  vertical: string | null;
  specs: Record<string, string>;
  demo: boolean;
  merchant_count: number;
  min_price_ngn: number | null;
  max_price_ngn: number | null;
  price_checked_at: string | null;
  region: string | null;
  summary: string | null;
  proposal_scores: {
    opportunity_score?: number;
    verdict?: string;
    fx_sensitivity?: string;
  } | null;
}

export interface PublicHome {
  categories: PublicCategory[];
  products: PublicProduct[];
  macro: {
    day: string;
    usd_ngn_official: number;
    pct_change_7d: number;
    notes: string | null;
  } | null;
  stats: {
    live_products: number;
    categories: number;
    tracked_clicks: number;
  };
}

export interface PublicProductDetail {
  product: PublicProduct & { proposal_id?: string | null };
  summary: string;
  market_context_ng: string;
  pros: string[];
  cons: string[];
  region: string;
  listings: Array<{
    id: string;
    merchant: string;
    url: string;
    short_slug?: string | null;
    cta_label?: string | null;
    condition: string | null;
    warranty: string | null;
    in_stock: boolean | null;
    last_seen: string | null;
    price_ngn: number | null;
  }>;
  price_history: Array<{
    day: string;
    min_price_ngn: number;
    max_price_ngn: number;
  }>;
  forecast: {
    opportunity_score?: number;
    verdict?: string;
    verdict_summary?: string;
    demand_30d_outlook?: string;
    price_outlook?: string;
    fx_sensitivity?: string;
    risk_flags?: string[];
    ai_assisted?: boolean;
  } | null;
  macro: PublicHome["macro"];
}

export interface ConciergeReply {
  answer: string;
  follow_up_tip: string | null;
  recommended: PublicProduct[];
  ai_assisted: boolean;
}

async function pubReq<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
    cache: "no-store",
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const publicApi = {
  home: (category?: string, q?: string) => {
    const params = new URLSearchParams();
    if (category) params.set("category", category);
    if (q) params.set("q", q);
    const qs = params.toString();
    return pubReq<PublicHome>(`/api/public/home${qs ? `?${qs}` : ""}`);
  },
  product: (id: string) => pubReq<PublicProductDetail>(`/api/public/products/${id}`),
  alert: (payload: {
    product_id: string;
    channel: "whatsapp" | "email";
    contact: string;
    target_price_ngn: number;
    ndpa_consent: boolean;
  }) =>
    pubReq<{ id: string; product_name: string; target_price_ngn: number }>("/api/public/alerts", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  concierge: (question: string) =>
    pubReq<ConciergeReply>("/api/public/concierge", {
      method: "POST",
      body: JSON.stringify({ question }),
    }),
};
