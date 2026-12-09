export interface Overview {
  principal: { email: string; role: string };
  kpis: {
    awaiting_decision: number;
    published_managed: number;
    live_products: number;
    active_agents: number;
    total_agents: number;
  };
  budget: {
    kill_switch: boolean;
    spend_today_usd: number;
    daily_ceiling_usd: number;
    proposals_today: number;
    max_proposals_per_day: number;
    ai_calls_today: number;
    max_ai_calls_per_day: number;
  };
  policy_version: string;
  guardian_alerts: Array<{
    id: number;
    severity: string;
    agent_id: string | null;
    rule: string;
    detail: string;
    created_at: string;
  }>;
}

export interface Proposal {
  id: string;
  type: string;
  title: string;
  entity_key: string | null;
  category_slug: string | null;
  state: string;
  risk_score: number;
  demo: boolean;
  can_decide: boolean;
  created_at: string;
  updated_at: string;
  payload: {
    price_range_ngn?: [number, number];
    region?: string;
    specs?: Record<string, string>;
    listings?: Array<{ merchant: string; url: string; price_ngn: number; warranty?: string }>;
    evidence?: Array<{ source: string; captured_at: string; note?: string }>;
  };
  assessments: Array<{
    agent_id: string;
    kind: string;
    confidence: number | null;
    result: {
      recommendation?: string;
      reasons?: string[];
      risks?: string[];
      opportunity_score?: number;
      verdict?: string;
      verdict_summary?: string;
      demand_30d_outlook?: string;
      price_outlook?: string;
      fx_sensitivity?: string;
      ai_assisted?: boolean;
    };
  }>;
}

export interface AgentRow {
  agent_id: string;
  display_name: string;
  division: string;
  role: string;
  model_tier: string;
  budget_daily_usd: number;
  spend_today_usd: number;
  schedule: string | null;
  status: "active" | "paused" | "disabled";
  last_run_at: string | null;
}

export interface MessageRow {
  id: string;
  type: string;
  from_agent: string;
  to_agents: string[];
  correlation_id: string | null;
  status: string;
  created_at: string;
  last_error: string | null;
}

export interface ProductRow {
  id: string;
  canonical_name: string;
  brand: string | null;
  category_slug: string | null;
  status: string;
  demo: boolean;
  listing_count: number;
  min_price_ngn: number | null;
  max_price_ngn: number | null;
}

export interface SourceRow {
  id: string;
  name: string;
  kind: string;
  base_url: string | null;
  allowed: boolean;
  pages_today: number;
  crawl_policy: { max_pages_per_day?: number; delay_seconds?: number };
}

export interface TrendRadar {
  macro: {
    day: string;
    usd_ngn_official: number;
    pct_change_7d: number;
    notes: string | null;
  } | null;
  signals: Array<{
    id: string;
    kind: string;
    title: string;
    category_hint: string | null;
    strength: number;
    region: string | null;
    detected_by: string;
    created_at: string;
  }>;
  by_category: Array<{ category: string; count: number; avg_strength: number }>;
}

export interface CampaignRow {
  id: string;
  proposal_id: string | null;
  title: string;
  category_slug: string | null;
  channels: string[];
  budget_ngn: number;
  timing_note: string | null;
  status: string;
  copy_drafts: {
    whatsapp?: string;
    tiktok_hook?: string;
    x_post?: string;
    seo_title?: string;
    seo_description?: string;
  };
  created_at: string;
}

export interface AffiliateRow {
  listing_id: string;
  product_id: string;
  product_title: string;
  category_slug: string | null;
  partner_name: string;
  affiliate_url: string | null;
  short_slug: string | null;
  cta_label: string | null;
  commission_note: string | null;
  price_ngn: number | null;
  clicks_total: number;
  clicks_today: number;
  clicks_7d: number;
  clicks_by_source: Record<string, number>;
}

export interface AffiliateOpportunityRow {
  id: string;
  slug: string;
  brand: string;
  program_name: string;
  category_slug: string | null;
  signup_url: string;
  commission_summary: string;
  payout_currency: string;
  payout_type: string;
  fit_score: number;
  reasoning: string | null;
  status: "new" | "applied" | "active" | "dismissed";
}

const SESSION_KEY = "savesmi_control_session";

export function getSessionToken(): string | null {
  if (typeof window === "undefined") return null;
  return window.localStorage.getItem(SESSION_KEY);
}

export function setSessionToken(token: string): void {
  if (typeof window !== "undefined") window.localStorage.setItem(SESSION_KEY, token);
}

export function clearSessionToken(): void {
  if (typeof window !== "undefined") window.localStorage.removeItem(SESSION_KEY);
}

export class AuthRequiredError extends Error {
  constructor(msg = "Sign in required") {
    super(msg);
    this.name = "AuthRequiredError";
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const token = getSessionToken();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...((init?.headers as Record<string, string>) || {}),
  };
  const res = await fetch(path, { ...init, headers, cache: "no-store" });
  if (res.status === 401) {
    clearSessionToken();
    const body = await res.json().catch(() => ({ detail: "Sign in required" }));
    throw new AuthRequiredError(body.detail || "Sign in required");
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(body.detail || `HTTP ${res.status}`);
  }
  return res.json();
}

export const api = {
  requestCode: (email: string) =>
    req<{ ok: boolean; message: string }>("/api/auth/request-code", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),
  verifyCode: (email: string, code: string) =>
    req<{ token: string; email: string; role: string }>("/api/auth/verify-code", {
      method: "POST",
      body: JSON.stringify({ email, code }),
    }),
  overview: () => req<Overview>("/api/overview"),
  proposals: () => req<Proposal[]>("/api/proposals"),
  agents: () => req<AgentRow[]>("/api/agents"),
  messages: () => req<MessageRow[]>("/api/messages?limit=40"),
  products: () => req<ProductRow[]>("/api/products"),
  sources: () => req<SourceRow[]>("/api/sources"),
  trends: () => req<TrendRadar>("/api/trends"),
  campaigns: () => req<CampaignRow[]>("/api/campaigns"),
  affiliates: () => req<AffiliateRow[]>("/api/affiliates"),
  affiliateOpportunities: () => req<AffiliateOpportunityRow[]>("/api/affiliates/opportunities"),
  runAffiliateScout: () =>
    req<{ ok: boolean; added: number; skipped: number; telegram_sent: number }>("/api/runs/affiliate-scout", {
      method: "POST",
    }),
  activateOpportunity: (oppId: string, affiliateUrl: string) =>
    req<{ listing_id: string; product_id: string; short_slug: string }>(
      `/api/affiliates/opportunities/${oppId}/activate`,
      { method: "POST", body: JSON.stringify({ affiliate_url: affiliateUrl }) },
    ),
  dismissOpportunity: (oppId: string) =>
    req<Record<string, unknown>>(`/api/affiliates/opportunities/${oppId}`, {
      method: "PATCH",
      body: JSON.stringify({ status: "dismissed" }),
    }),
  createAffiliate: (payload: {
    product_title: string;
    partner_name: string;
    category_slug: string;
    affiliate_url: string;
    short_slug: string;
    price_ngn: number;
    cta_label: string;
    commission_note?: string;
  }) =>
    req<{ listing_id: string; product_id: string; short_slug: string }>("/api/affiliates", {
      method: "POST",
      body: JSON.stringify(payload),
    }),
  updateAffiliate: (
    listingId: string,
    payload: { affiliate_url?: string; cta_label?: string; commission_note?: string; price_ngn?: number },
  ) =>
    req<Record<string, unknown>>(`/api/affiliates/${listingId}`, {
      method: "PATCH",
      body: JSON.stringify(payload),
    }),
  decide: (id: string, decision: "approve" | "reject" | "changes", reason?: string) =>
    req<{ proposal_id: string; state: string }>(`/api/proposals/${id}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision, reason }),
    }),
  analyse: (id: string) =>
    req<{ proposal_id: string; opportunity_score: number; verdict: string }>(`/api/proposals/${id}/analyse`, {
      method: "POST",
    }),
  runDemo: (sampleIndex: number) =>
    req<{ signal_id: string; title: string; messages_delivered: number }>("/api/runs/demo", {
      method: "POST",
      body: JSON.stringify({ sample_index: sampleIndex }),
    }),
  runNightly: () => req<Record<string, unknown>>("/api/runs/nightly", { method: "POST" }),
  runSearchScout: () =>
    req<{ ok: boolean; checked?: number; signals: number; error?: string }>("/api/runs/search-scout", {
      method: "POST",
    }),
  runMacroScout: () =>
    req<{ ok: boolean; usd_ngn?: number; pct_change_7d?: number; error?: string }>("/api/runs/macro-scout", {
      method: "POST",
    }),
  sendDigest: () =>
    req<{ recipients: number; sent: number; token_configured: boolean; header: string; card_count: number }>(
      "/api/telegram/digest",
      { method: "POST" },
    ),
  setKillSwitch: (enabled: boolean, reason?: string) =>
    req<{ kill_switch: boolean }>("/api/guardian/kill-switch", {
      method: "POST",
      body: JSON.stringify({ enabled, reason }),
    }),
  patchAgent: (agentId: string, status: "active" | "paused") =>
    req<AgentRow>(`/api/agents/${agentId}`, {
      method: "PATCH",
      body: JSON.stringify({ status }),
    }),
  patchSource: (sourceId: string, allowed: boolean) =>
    req<SourceRow>(`/api/sources/${sourceId}`, {
      method: "PATCH",
      body: JSON.stringify({ allowed }),
    }),
};

export function formatNgn(amount: number | null | undefined): string {
  if (amount == null) return "—";
  return `₦${Math.round(amount).toLocaleString("en-NG")}`;
}
