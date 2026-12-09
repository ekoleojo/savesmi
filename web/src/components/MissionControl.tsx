"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  api,
  AuthRequiredError,
  clearSessionToken,
  formatNgn,
  setSessionToken,
  type AffiliateOpportunityRow,
  type AffiliateRow,
  type AgentRow,
  type CampaignRow,
  type MessageRow,
  type Overview,
  type ProductRow,
  type Proposal,
  type SourceRow,
  type TrendRadar,
} from "@/lib/api";

type Tab = "today" | "inbox" | "affiliates" | "trends" | "campaigns" | "agents" | "sources" | "catalogue" | "messages";

export default function MissionControl() {
  const [tab, setTab] = useState<Tab>("today");
  const [needsAuth, setNeedsAuth] = useState(false);
  const [loginEmail, setLoginEmail] = useState("e.koleojo@gmail.com");
  const [loginCode, setLoginCode] = useState("");
  const [codeSent, setCodeSent] = useState(false);
  const [authMsg, setAuthMsg] = useState<string | null>(null);
  const [overview, setOverview] = useState<Overview | null>(null);
  const [proposals, setProposals] = useState<Proposal[]>([]);
  const [agents, setAgents] = useState<AgentRow[]>([]);
  const [sources, setSources] = useState<SourceRow[]>([]);
  const [trends, setTrends] = useState<TrendRadar | null>(null);
  const [campaigns, setCampaigns] = useState<CampaignRow[]>([]);
  const [affiliates, setAffiliates] = useState<AffiliateRow[]>([]);
  const [opportunities, setOpportunities] = useState<AffiliateOpportunityRow[]>([]);
  const [oppUrls, setOppUrls] = useState<Record<string, string>>({});
  const [affEdits, setAffEdits] = useState<Record<string, string>>({});
  const [newAff, setNewAff] = useState({
    product_title: "",
    partner_name: "",
    category_slug: "online-learning",
    affiliate_url: "",
    short_slug: "",
    price_ngn: "350000",
    cta_label: "Apply Now →",
    commission_note: "",
  });
  const [messages, setMessages] = useState<MessageRow[]>([]);
  const [products, setProducts] = useState<ProductRow[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [demoCounter, setDemoCounter] = useState(0);
  const [toast, setToast] = useState<string | null>(null);

  const notify = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? null : cur)), 3600);
  };

  const refresh = useCallback(async () => {
    try {
      const [ov, pr, ag, sr, tr, cm, af, op, ms, pd] = await Promise.all([
        api.overview(),
        api.proposals(),
        api.agents(),
        api.sources(),
        api.trends(),
        api.campaigns(),
        api.affiliates(),
        api.affiliateOpportunities(),
        api.messages(),
        api.products(),
      ]);
      setNeedsAuth(false);
      setOverview(ov);
      setProposals(pr);
      setAgents(ag);
      setSources(sr);
      setTrends(tr);
      setCampaigns(cm);
      setAffiliates(af);
      setOpportunities(op);
      setAffEdits((prev) => {
        const next = { ...prev };
        for (const a of af) {
          if (next[a.listing_id] === undefined) next[a.listing_id] = a.affiliate_url || "";
        }
        return next;
      });
      setMessages(ms);
      setProducts(pd);
      setError(null);
    } catch (e) {
      if (e instanceof AuthRequiredError) {
        setNeedsAuth(true);
        setOverview(null);
        setError(null);
      } else {
        setError(e instanceof Error ? e.message : "Failed to load Mission Control");
      }
    } finally {
      setLoading(false);
    }
  }, []);

  const handleRequestCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy("auth-req");
    setAuthMsg(null);
    try {
      const res = await api.requestCode(loginEmail);
      setCodeSent(true);
      setAuthMsg(res.message);
    } catch (err) {
      setAuthMsg(err instanceof Error ? err.message : "Could not send code");
    } finally {
      setBusy(null);
    }
  };

  const handleVerifyCode = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy("auth-ver");
    setAuthMsg(null);
    try {
      const res = await api.verifyCode(loginEmail, loginCode);
      setSessionToken(res.token);
      setLoginCode("");
      setCodeSent(false);
      setNeedsAuth(false);
      await refresh();
    } catch (err) {
      setAuthMsg(err instanceof Error ? err.message : "Invalid code");
    } finally {
      setBusy(null);
    }
  };

  const handleSignOut = () => {
    clearSessionToken();
    setOverview(null);
    setNeedsAuth(true);
  };

  useEffect(() => {
    refresh();
  }, [refresh]);

  const handleDemoRun = async () => {
    setBusy("demo");
    try {
      const res = await api.runDemo(demoCounter);
      setDemoCounter((n) => n + 1);
      await refresh();
      notify(`Agent round-trip complete: ${res.title} (${res.messages_delivered} messages)`);
      setTab("inbox");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Demo run failed");
    } finally {
      setBusy(null);
    }
  };

  const handleNightly = async () => {
    setBusy("nightly");
    try {
      await api.runNightly();
      await refresh();
      notify("Nightly Budget Mode batch completed");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Nightly run failed");
    } finally {
      setBusy(null);
    }
  };

  const handleSearchScout = async () => {
    setBusy("search");
    try {
      const res = await api.runSearchScout();
      await refresh();
      notify(res.ok ? `Search Scout: ${res.signals} matching Nigerian trends` : `Search Scout: ${res.error}`);
    } catch (e) {
      notify(e instanceof Error ? e.message : "Search Scout failed");
    } finally {
      setBusy(null);
    }
  };

  const handleMacroScout = async () => {
    setBusy("macro");
    try {
      const res = await api.runMacroScout();
      await refresh();
      notify(
        res.ok && res.usd_ngn
          ? `FX updated: ₦${res.usd_ngn.toLocaleString("en-NG")}/USD (${res.pct_change_7d ?? 0}%)`
          : `Macro Scout: ${res.error}`,
      );
    } catch (e) {
      notify(e instanceof Error ? e.message : "Macro Scout failed");
    } finally {
      setBusy(null);
    }
  };

  const handleAnalyse = async (id: string) => {
    setBusy(`an-${id}`);
    try {
      const res = await api.analyse(id);
      await refresh();
      notify(`Analyst (${id}): ${res.opportunity_score}/100 · ${res.verdict.replace("_", " ").toUpperCase()}`);
    } catch (e) {
      notify(e instanceof Error ? e.message : "Analyst failed");
    } finally {
      setBusy(null);
    }
  };

  const handleDigest = async () => {
    setBusy("digest");
    try {
      const res = await api.sendDigest();
      notify(
        res.token_configured
          ? `Telegram digest sent to ${res.sent}/${res.recipients} reviewers (${res.card_count} cards)`
          : `Digest ready (${res.card_count} cards) — set TELEGRAM_BOT_TOKEN to deliver`,
      );
    } catch (e) {
      notify(e instanceof Error ? e.message : "Digest failed");
    } finally {
      setBusy(null);
    }
  };

  const handleToggleSource = async (s: SourceRow) => {
    setBusy(s.id);
    try {
      await api.patchSource(s.id, !s.allowed);
      await refresh();
      notify(`${s.name} ${!s.allowed ? "allow-listed" : "disabled"}`);
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to update source");
    } finally {
      setBusy(null);
    }
  };

  const handleDecision = async (id: string, decision: "approve" | "reject" | "changes") => {
    setBusy(id);
    try {
      const res = await api.decide(id, decision);
      await refresh();
      notify(`${id} marked ${res.state}`);
    } catch (e) {
      notify(e instanceof Error ? e.message : "Decision failed");
    } finally {
      setBusy(null);
    }
  };

  const handleKillSwitch = async () => {
    if (!overview) return;
    const next = !overview.budget.kill_switch;
    setBusy("kill");
    try {
      await api.setKillSwitch(next, next ? "Paused from Mission Control" : "Resumed from Mission Control");
      await refresh();
      notify(next ? "Kill switch ENGAGED — all agents paused" : "Kill switch released");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to toggle kill switch");
    } finally {
      setBusy(null);
    }
  };

  const handleToggleAgent = async (a: AgentRow) => {
    const next = a.status === "active" ? "paused" : "active";
    setBusy(a.agent_id);
    try {
      await api.patchAgent(a.agent_id, next);
      await refresh();
      notify(`${a.display_name} set to ${next}`);
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to update agent");
    } finally {
      setBusy(null);
    }
  };

  const handleSaveAffiliateUrl = async (listingId: string) => {
    const url = (affEdits[listingId] || "").trim();
    if (!url) return;
    setBusy(`aff-${listingId}`);
    try {
      await api.updateAffiliate(listingId, { affiliate_url: url });
      await refresh();
      notify("Referral link updated live on savesmi.com");
    } catch (e) {
      notify(e instanceof Error ? e.message : "Failed to update referral link");
    } finally {
      setBusy(null);
    }
  };

  const handleCreateAffiliate = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy("new-aff");
    try {
      await api.createAffiliate({
        ...newAff,
        price_ngn: Number(newAff.price_ngn) || 100000,
      });
      setNewAff({
        product_title: "",
        partner_name: "",
        category_slug: "online-learning",
        affiliate_url: "",
        short_slug: "",
        price_ngn: "350000",
        cta_label: "Apply Now →",
        commission_note: "",
      });
      await refresh();
      notify("Affiliate partner published live on savesmi.com");
    } catch (err) {
      notify(err instanceof Error ? err.message : "Failed to create affiliate partner");
    } finally {
      setBusy(null);
    }
  };

  const awaiting = proposals.filter((p) => p.state === "awaiting_founder");
  const spendPct = overview
    ? Math.min(100, (overview.budget.spend_today_usd / Math.max(0.01, overview.budget.daily_ceiling_usd)) * 100)
    : 0;

  return (
    <>
      <header className="topbar">
        <div className="topbar-inner">
          <div className="brand">
            <span className="coin" aria-hidden="true">₦</span>
            <span className="brand-name">Savesmi</span>
            <span className="brand-sub">Mission Control</span>
          </div>

          <nav className="nav-tabs" aria-label="Mission Control sections">
            <button id="tab-today" className={`nav-tab ${tab === "today" ? "active" : ""}`} onClick={() => setTab("today")}>
              Today
            </button>
            <button id="tab-inbox" className={`nav-tab ${tab === "inbox" ? "active" : ""}`} onClick={() => setTab("inbox")}>
              Inbox{awaiting.length > 0 ? ` (${awaiting.length})` : ""}
            </button>
            <button id="tab-affiliates" className={`nav-tab ${tab === "affiliates" ? "active" : ""}`} onClick={() => setTab("affiliates")}>
              Affiliates{affiliates.length > 0 ? ` (${affiliates.length})` : ""}
            </button>
            <button id="tab-trends" className={`nav-tab ${tab === "trends" ? "active" : ""}`} onClick={() => setTab("trends")}>
              Trend Radar
            </button>
            <button id="tab-campaigns" className={`nav-tab ${tab === "campaigns" ? "active" : ""}`} onClick={() => setTab("campaigns")}>
              Campaigns{campaigns.length > 0 ? ` (${campaigns.length})` : ""}
            </button>
            <button id="tab-agents" className={`nav-tab ${tab === "agents" ? "active" : ""}`} onClick={() => setTab("agents")}>
              Agents
            </button>
            <button id="tab-sources" className={`nav-tab ${tab === "sources" ? "active" : ""}`} onClick={() => setTab("sources")}>
              Sources
            </button>
            <button id="tab-catalogue" className={`nav-tab ${tab === "catalogue" ? "active" : ""}`} onClick={() => setTab("catalogue")}>
              Catalogue
            </button>
            <button id="tab-messages" className={`nav-tab ${tab === "messages" ? "active" : ""}`} onClick={() => setTab("messages")}>
              Audit
            </button>
          </nav>

          <div className="topbar-right">
            <Link href="/" className="nav-tab" style={{ textDecoration: "none" }}>
              Storefront →
            </Link>
            {overview && (
              <>
                <span className="user-meta">
                  {overview.principal.email} · {overview.principal.role}
                </span>
                <button className="btn btn-sm" onClick={handleSignOut}>Sign out</button>
              </>
            )}
            <button
              id="btn-kill-switch"
              className={`btn btn-sm ${overview?.budget.kill_switch ? "btn-danger" : "btn-ghost-danger"}`}
              onClick={handleKillSwitch}
              disabled={busy === "kill" || !overview}
            >
              {overview?.budget.kill_switch ? "Kill Switch: ON" : "Kill Switch"}
            </button>
          </div>
        </div>
      </header>

      <main className="shell">
        {needsAuth && (
          <section className="card" style={{ maxWidth: 440, margin: "48px auto" }}>
            <div className="brand" style={{ marginBottom: 14 }}>
              <span className="coin" aria-hidden="true">₦</span>
              <span className="brand-name">Savesmi Mission Control</span>
            </div>
            <h1 style={{ fontSize: 20, marginBottom: 6 }}>Owner &amp; Reviewer Sign-In</h1>
            <p className="section-sub" style={{ marginBottom: 16 }}>
              Enter your authorised reviewer email to receive a 6-digit login code in <strong>@savesmibot</strong> on Telegram.
            </p>
            <form onSubmit={handleRequestCode} style={{ marginBottom: codeSent ? 16 : 0 }}>
              <label className="field">
                Reviewer Email
                <input
                  required
                  type="email"
                  className="input"
                  value={loginEmail}
                  onChange={(e) => setLoginEmail(e.target.value)}
                />
              </label>
              <button type="submit" className="btn btn-primary" disabled={busy === "auth-req"}>
                {busy === "auth-req" ? "Sending…" : codeSent ? "Resend Code to @savesmibot" : "Send Login Code to @savesmibot"}
              </button>
            </form>

            {codeSent && (
              <form onSubmit={handleVerifyCode} style={{ paddingTop: 14, borderTop: "1px solid var(--border)" }}>
                <label className="field">
                  6-Digit Code from @savesmibot
                  <input
                    required
                    inputMode="numeric"
                    className="input mono"
                    placeholder="123456"
                    value={loginCode}
                    onChange={(e) => setLoginCode(e.target.value)}
                  />
                </label>
                <button type="submit" className="btn btn-primary" disabled={busy === "auth-ver"}>
                  {busy === "auth-ver" ? "Verifying…" : "Unlock Mission Control"}
                </button>
              </form>
            )}

            {authMsg && <p style={{ fontSize: 13.5, marginTop: 12, color: "var(--emerald)" }}>{authMsg}</p>}
          </section>
        )}
        {overview?.budget.kill_switch && (
          <div className="banner-danger" role="alert">
            <span>
              <strong>Global Kill Switch is ON.</strong> All agent runs and message publishing are halted by the Guardian.
            </span>
            <button className="btn btn-sm btn-danger" onClick={handleKillSwitch}>
              Release Kill Switch
            </button>
          </div>
        )}

        {error && (
          <div className="banner-danger" role="alert">
            <span>Could not reach Savesmi backend: {error}</span>
            <button className="btn btn-sm" onClick={refresh}>Retry</button>
          </div>
        )}

        {loading && !overview ? (
          <div className="card empty-state">Loading Mission Control…</div>
        ) : null}

        {overview && tab === "today" && (
          <>
            <div className="section-head">
              <div>
                <h1>Morning Brief & Operations</h1>
                <p className="section-sub">
                  Nightly Budget Mode · Policy <span className="mono">{overview.policy_version}</span> · Daily ceiling{" "}
                  <span className="mono">${overview.budget.daily_ceiling_usd.toFixed(2)}</span>
                </p>
              </div>
              <button
                id="btn-demo-roundtrip"
                className="btn btn-primary"
                onClick={handleDemoRun}
                disabled={busy === "demo" || overview.budget.kill_switch}
              >
                {busy === "demo" ? "Running agents…" : "Run Demo Agent Round-Trip"}
              </button>
            </div>

            <section className="kpi-grid" aria-label="Key metrics">
              <div className="card">
                <div className="kpi-label">Awaiting Your Decision</div>
                <div className="kpi-value">{overview.kpis.awaiting_decision}</div>
                <div className="kpi-foot">
                  {overview.budget.proposals_today} of {overview.budget.max_proposals_per_day} daily cap
                </div>
              </div>

              <div className="card">
                <div className="kpi-label">Live Products</div>
                <div className="kpi-value">{overview.kpis.live_products}</div>
                <div className="kpi-foot">{overview.kpis.published_managed} managed by Product Manager</div>
              </div>

              <div className="card">
                <div className="kpi-label">Active Agents</div>
                <div className="kpi-value">
                  {overview.kpis.active_agents}/{overview.kpis.total_agents}
                </div>
                <div className="kpi-foot">Phase 0 pipeline active · Phase 1–3 paused</div>
              </div>

              <div className="card">
                <div className="kpi-label">Spend Today</div>
                <div className="kpi-value">${overview.budget.spend_today_usd.toFixed(2)}</div>
                <div className="meter">
                  <div
                    className={`meter-fill ${spendPct >= 95 ? "danger" : spendPct >= 75 ? "warn" : ""}`}
                    style={{ width: `${spendPct}%` }}
                  />
                </div>
                <div className="kpi-foot">
                  of ${overview.budget.daily_ceiling_usd.toFixed(2)} ceiling · {overview.budget.ai_calls_today}/
                  {overview.budget.max_ai_calls_per_day} AI calls
                </div>
              </div>
            </section>

            <div className="two-col">
              <section className="card">
                <div className="section-head" style={{ marginBottom: 12 }}>
                  <h2 style={{ fontSize: 16 }}>Next Decisions</h2>
                  <button className="btn btn-sm" onClick={() => setTab("inbox")}>
                    Open Inbox ({awaiting.length})
                  </button>
                </div>
                {awaiting.length === 0 ? (
                  <div className="empty-state" style={{ padding: "24px 12px" }}>
                    <h3>Inbox is clear</h3>
                    <p style={{ margin: 0, fontSize: 13.5 }}>
                      Click &ldquo;Run Demo Agent Round-Trip&rdquo; to send a test product through Scout → Catalog Builder → Approval Agent.
                    </p>
                  </div>
                ) : (
                  <div className="stack">
                    {awaiting.slice(0, 4).map((p) => {
                      const app = p.assessments.find((a) => a.kind === "approval");
                      return (
                        <div key={p.id} style={{ paddingBottom: 12, borderBottom: "1px solid var(--border)" }}>
                          <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}>
                            <strong>{p.title}</strong>
                            <span className="mono" style={{ fontSize: 12.5, color: "var(--muted)" }}>{p.id}</span>
                          </div>
                          <div className="meta-line">
                            {p.category_slug} · Risk {p.risk_score}/100
                            {app?.result?.recommendation ? ` · Approval Agent: ${app.result.recommendation.toUpperCase()}` : ""}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </section>

              <section className="card">
                <h2 style={{ fontSize: 16, marginBottom: 12 }}>Guardian Events</h2>
                {overview.guardian_alerts.length === 0 ? (
                  <p style={{ color: "var(--muted)", fontSize: 13.5, margin: 0 }}>
                    No blocks or warnings today. All agents within policy.
                  </p>
                ) : (
                  <div className="stack" style={{ gap: 10 }}>
                    {overview.guardian_alerts.map((ev) => (
                      <div key={ev.id} style={{ fontSize: 13, borderBottom: "1px solid var(--border)", paddingBottom: 8 }}>
                        <span className={`status-text status-${ev.severity}`}>{ev.severity.toUpperCase()}</span>{" "}
                        <span className="mono" style={{ fontSize: 12, color: "var(--subtle)" }}>{ev.rule}</span>
                        <div style={{ color: "var(--ink)", marginTop: 2 }}>{ev.detail}</div>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            </div>
          </>
        )}

        {overview && tab === "inbox" && (
          <>
            <div className="section-head">
              <div>
                <h1>Approval Inbox</h1>
                <p className="section-sub">
                  Every product drafted by the Catalog Builder and screened by the Approval Agent lands here.
                </p>
              </div>
              <button
                className="btn btn-primary"
                onClick={handleDemoRun}
                disabled={busy === "demo" || overview.budget.kill_switch}
              >
                {busy === "demo" ? "Running…" : "Run Demo Round-Trip"}
              </button>
            </div>

            {proposals.length === 0 ? (
              <div className="card empty-state">
                <h3>No proposals yet</h3>
                <p>Run a demo round-trip to watch the agents draft, review and queue a Nigerian market product.</p>
              </div>
            ) : (
              <div className="stack">
                {proposals.map((p) => {
                  const app = p.assessments.find((a) => a.kind === "approval");
                  const fc = [...p.assessments].reverse().find((a) => a.kind === "forecast");
                  const pr = p.payload.price_range_ngn;
                  return (
                    <article key={p.id} className="card">
                      <div className="proposal-top">
                        <div>
                          <h2 style={{ fontSize: 18 }}>{p.title}</h2>
                          <div className="meta-line">
                            <span className="mono">{p.id}</span> · {p.category_slug || "uncategorised"} ·{" "}
                            {p.payload.region || "Nigeria"} · Risk <span className="mono">{p.risk_score}/100</span>
                            {p.demo ? " · Demo" : ""}
                          </div>
                        </div>
                        <div style={{ textAlign: "right" }}>
                          <div className={`status-text status-${p.state}`}>{p.state.replace(/_/g, " ").toUpperCase()}</div>
                          {pr && (
                            <div className="mono" style={{ fontSize: 15, fontWeight: 600, marginTop: 2 }}>
                              {formatNgn(pr[0])} – {formatNgn(pr[1])}
                            </div>
                          )}
                        </div>
                      </div>

                      <div className="proposal-grid">
                        <div>
                          <div className="label-sm">Approval Agent Recommendation</div>
                          {app ? (
                            <>
                              <div className="good-text" style={{ marginBottom: 6 }}>
                                Recommend {(app.result.recommendation || "review").toUpperCase()} ·{" "}
                                <span className="mono">{Math.round((app.confidence || 0) * 100)}%</span> confidence
                              </div>
                              <ul className="list-plain">
                                {(app.result.reasons || []).map((r, i) => <li key={i}>{r}</li>)}
                                {(app.result.risks || []).map((r, i) => (
                                  <li key={`risk-${i}`} className="risk-text">Risk: {r}</li>
                                ))}
                              </ul>
                            </>
                          ) : (
                            <p style={{ margin: 0, fontSize: 13.5, color: "var(--muted)" }}>Pending review.</p>
                          )}

                          <div className="label-sm" style={{ marginTop: 14 }}>Analyst Forecast</div>
                          {fc ? (
                            <div style={{ fontSize: 13.5 }}>
                              <strong>
                                Opportunity <span className="mono">{fc.result.opportunity_score}/100</span>
                              </strong>{" "}
                              · Verdict:{" "}
                              <span className="good-text">
                                {(fc.result.verdict || "neutral").replace("_", " ").toUpperCase()}
                              </span>{" "}
                              · FX: {fc.result.fx_sensitivity || "—"}
                              {fc.result.ai_assisted ? " · Gemini 4 Neon" : ""}
                              {fc.result.verdict_summary && (
                                <p style={{ margin: "4px 0 0", color: "var(--muted)" }}>{fc.result.verdict_summary}</p>
                              )}
                            </div>
                          ) : (
                            <p style={{ margin: 0, fontSize: 13.5, color: "var(--muted)" }}>No forecast yet.</p>
                          )}
                        </div>

                        <div>
                          <div className="label-sm">Merchant Evidence ({p.payload.listings?.length || 0})</div>
                          <ul className="list-plain">
                            {(p.payload.listings || []).map((l, i) => (
                              <li key={i}>
                                <strong>{l.merchant}</strong> · <span className="mono">{formatNgn(l.price_ngn)}</span>
                                {l.warranty ? ` · ${l.warranty}` : ""}
                              </li>
                            ))}
                          </ul>
                        </div>
                      </div>

                      <div className="actions-row">
                        {p.state === "awaiting_founder" && p.can_decide && (
                          <>
                            <button
                              id={`approve-${p.id}`}
                              className="btn btn-primary"
                              disabled={busy === p.id}
                              onClick={() => handleDecision(p.id, "approve")}
                            >
                              Approve & Publish
                            </button>
                            <button
                              className="btn"
                              disabled={busy === p.id}
                              onClick={() => handleDecision(p.id, "changes")}
                            >
                              Request Changes
                            </button>
                            <button
                              className="btn btn-ghost-danger"
                              disabled={busy === p.id}
                              onClick={() => handleDecision(p.id, "reject")}
                            >
                              Reject
                            </button>
                          </>
                        )}
                        <button
                          className="btn btn-sm"
                          disabled={busy === `an-${p.id}` || overview.budget.kill_switch}
                          onClick={() => handleAnalyse(p.id)}
                        >
                          {busy === `an-${p.id}` ? "Analysing…" : "Run Gemini Analyst"}
                        </button>
                      </div>
                    </article>
                  );
                })}
              </div>
            )}
          </>
        )}

        {overview && tab === "affiliates" && (
          <>
            <div className="section-head">
              <div>
                <h1>Affiliates &amp; Referral Links</h1>
                <p className="section-sub">
                  Update referral URLs anytime without redeploying, track clicks by channel, and activate AI-discovered Nigerian &amp; diaspora programmes.
                </p>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button
                  className="btn btn-primary btn-sm"
                  disabled={busy === "aff-scout" || overview.budget.kill_switch}
                  onClick={async () => {
                    setBusy("aff-scout");
                    try {
                      const res = await api.runAffiliateScout();
                      await refresh();
                      notify(`Affiliate Scout: ${res.added} new opportunities found`);
                    } catch (e) {
                      notify(e instanceof Error ? e.message : "Affiliate Scout failed");
                    } finally {
                      setBusy(null);
                    }
                  }}
                >
                  {busy === "aff-scout" ? "Scouting…" : "Run Affiliate Scout"}
                </button>
                <button className="btn btn-sm" onClick={refresh}>Refresh Clicks</button>
              </div>
            </div>

            {affiliates.length === 0 ? (
              <div className="card empty-state" style={{ marginBottom: 20 }}>
                <h3>No affiliate partners yet</h3>
                <p>Add your first referral partner below (e.g. Miva Open University).</p>
              </div>
            ) : (
              <div className="stack" style={{ marginBottom: 24 }}>
                {affiliates.map((a) => (
                  <article key={a.listing_id} className="card">
                    <div className="proposal-top">
                      <div>
                        <h2 style={{ fontSize: 18 }}>{a.product_title}</h2>
                        <div className="meta-line">
                          {a.partner_name} · {a.category_slug} ·{" "}
                          <span className="mono">{formatNgn(a.price_ngn)}</span>
                          {a.commission_note ? ` · ${a.commission_note}` : ""}
                        </div>
                      </div>
                      <div style={{ textAlign: "right" }}>
                        <div className="kpi-value" style={{ fontSize: 22, marginTop: 0 }}>
                          {a.clicks_total} clicks
                        </div>
                        <div className="kpi-foot">
                          Today: <span className="mono">{a.clicks_today}</span> · 7d: <span className="mono">{a.clicks_7d}</span>
                        </div>
                      </div>
                    </div>

                    <div style={{ marginTop: 14, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                      <input
                        aria-label={`Referral URL for ${a.partner_name}`}
                        className="input mono"
                        style={{ flex: 1, minWidth: 260, fontSize: 12.5 }}
                        value={affEdits[a.listing_id] ?? a.affiliate_url ?? ""}
                        onChange={(e) => setAffEdits((cur) => ({ ...cur, [a.listing_id]: e.target.value }))}
                      />
                      <button
                        className="btn btn-primary btn-sm"
                        disabled={busy === `aff-${a.listing_id}`}
                        onClick={() => handleSaveAffiliateUrl(a.listing_id)}
                      >
                        {busy === `aff-${a.listing_id}` ? "Saving…" : "Update Referral Link"}
                      </button>
                      <Link
                        href={`/products/${a.product_id}`}
                        className="btn btn-sm"
                        style={{ textDecoration: "none" }}
                      >
                        View Live Page →
                      </Link>
                    </div>

                    <div className="meta-line" style={{ marginTop: 10 }}>
                      {a.short_slug && (
                        <>
                          Branded short links:{" "}
                          <span className="mono">savesmi.com/go/{a.short_slug}?src=whatsapp</span> ·{" "}
                          <span className="mono">savesmi.com/go/{a.short_slug}?src=tiktok</span>
                        </>
                      )}
                      {Object.keys(a.clicks_by_source || {}).length > 0 && (
                        <>
                          {" "}· Sources:{" "}
                          <span className="mono">
                            {Object.entries(a.clicks_by_source)
                              .map(([k, v]) => `${k}:${v}`)
                              .join(" · ")}
                          </span>
                        </>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            )}

            {opportunities.filter((o) => o.status !== "active").length > 0 && (
              <section style={{ marginBottom: 24 }}>
                <div className="section-head" style={{ marginBottom: 12 }}>
                  <div>
                    <h2 style={{ fontSize: 18 }}>
                      Discovered Opportunities ({opportunities.filter((o) => o.status !== "active").length})
                    </h2>
                    <p className="section-sub">
                      Scored by Affiliate Scout. Step 1: sign up at the brand. Step 2: paste your personal referral URL to publish live on savesmi.com.
                    </p>
                  </div>
                </div>
                <div className="stack">
                  {opportunities
                    .filter((o) => o.status !== "active")
                    .map((o) => (
                      <article key={o.id} className="card">
                        <div className="proposal-top">
                          <div>
                            <h3 style={{ fontSize: 16 }}>{o.program_name}</h3>
                            <div className="meta-line">
                              {o.brand} · {o.category_slug} · <strong className="good-text">{o.commission_summary}</strong>
                            </div>
                            {o.reasoning && (
                              <p style={{ margin: "6px 0 0", fontSize: 13, color: "var(--muted)" }}>{o.reasoning}</p>
                            )}
                          </div>
                          <div style={{ textAlign: "right" }}>
                            <div className="mono" style={{ fontWeight: 600, fontSize: 16, color: "var(--emerald)" }}>
                              {o.fit_score}/100
                            </div>
                            <div className="meta-line" style={{ marginTop: 2 }}>/go/{o.slug}</div>
                          </div>
                        </div>

                        <div style={{ marginTop: 12, display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                          <a
                            href={o.signup_url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="btn btn-sm"
                            style={{ textDecoration: "none" }}
                          >
                            1. Join {o.brand} →
                          </a>
                          <input
                            className="input mono"
                            style={{ flex: 1, minWidth: 240, fontSize: 12.5 }}
                            placeholder={`2. Paste your ${o.brand} referral URL here…`}
                            value={oppUrls[o.id] || ""}
                            onChange={(e) => setOppUrls((cur) => ({ ...cur, [o.id]: e.target.value }))}
                          />
                          <button
                            className="btn btn-primary btn-sm"
                            disabled={!oppUrls[o.id]?.trim() || busy === `act-${o.id}`}
                            onClick={async () => {
                              setBusy(`act-${o.id}`);
                              try {
                                const res = await api.activateOpportunity(o.id, oppUrls[o.id].trim());
                                await refresh();
                                notify(`${o.brand} is LIVE at savesmi.com/go/${res.short_slug}`);
                              } catch (e) {
                                notify(e instanceof Error ? e.message : "Activation failed");
                              } finally {
                                setBusy(null);
                              }
                            }}
                          >
                            {busy === `act-${o.id}` ? "Publishing…" : "Publish Live"}
                          </button>
                          <button
                            className="btn btn-ghost-danger btn-sm"
                            onClick={async () => {
                              await api.dismissOpportunity(o.id);
                              await refresh();
                            }}
                          >
                            Dismiss
                          </button>
                        </div>
                      </article>
                    ))}
                </div>
              </section>
            )}

            <section className="card">
              <h2 style={{ fontSize: 17, marginBottom: 12 }}>Add New Referral Partner</h2>
              <form onSubmit={handleCreateAffiliate} className="calc-grid">
                <label className="field">
                  Product / Programme Title
                  <input
                    required
                    className="input"
                    placeholder="e.g. Miva Open University — Online BSc Degrees"
                    value={newAff.product_title}
                    onChange={(e) => setNewAff({ ...newAff, product_title: e.target.value })}
                  />
                </label>
                <label className="field">
                  Partner Name
                  <input
                    required
                    className="input"
                    placeholder="e.g. Miva Open University"
                    value={newAff.partner_name}
                    onChange={(e) => setNewAff({ ...newAff, partner_name: e.target.value })}
                  />
                </label>
                <label className="field">
                  Referral / Affiliate URL
                  <input
                    required
                    type="url"
                    className="input mono"
                    placeholder="https://miva.edu.ng/apply?ref=..."
                    value={newAff.affiliate_url}
                    onChange={(e) => setNewAff({ ...newAff, affiliate_url: e.target.value })}
                  />
                </label>
                <label className="field">
                  Short Link Slug (savesmi.com/go/slug)
                  <input
                    required
                    className="input mono"
                    placeholder="miva"
                    value={newAff.short_slug}
                    onChange={(e) => setNewAff({ ...newAff, short_slug: e.target.value.toLowerCase() })}
                  />
                </label>
                <label className="field">
                  Sector
                  <select
                    className="input"
                    value={newAff.category_slug}
                    onChange={(e) => setNewAff({ ...newAff, category_slug: e.target.value })}
                  >
                    <option value="online-learning">Online Learning &amp; Education</option>
                    <option value="phones">Smartphones</option>
                    <option value="solar-inverters">Solar &amp; Inverters</option>
                    <option value="generators">Generators</option>
                    <option value="laptops">Laptops</option>
                    <option value="appliances">Home Appliances</option>
                    <option value="internet-data">Internet &amp; 5G / Fibre</option>
                  </select>
                </label>
                <label className="field">
                  Starting Price / Tuition (₦)
                  <input
                    required
                    type="number"
                    className="input mono"
                    value={newAff.price_ngn}
                    onChange={(e) => setNewAff({ ...newAff, price_ngn: e.target.value })}
                  />
                </label>
                <label className="field">
                  CTA Button Label
                  <input
                    required
                    className="input"
                    value={newAff.cta_label}
                    onChange={(e) => setNewAff({ ...newAff, cta_label: e.target.value })}
                  />
                </label>
                <label className="field">
                  Commission Note (internal)
                  <input
                    className="input"
                    placeholder="e.g. Referral commission per enrolled student"
                    value={newAff.commission_note}
                    onChange={(e) => setNewAff({ ...newAff, commission_note: e.target.value })}
                  />
                </label>
                <div style={{ gridColumn: "1 / -1" }}>
                  <button type="submit" className="btn btn-primary" disabled={busy === "new-aff"}>
                    {busy === "new-aff" ? "Publishing…" : "Publish Affiliate Partner to savesmi.com"}
                  </button>
                </div>
              </form>
            </section>
          </>
        )}

        {overview && tab === "trends" && (
          <>
            <div className="section-head">
              <div>
                <h1>Trend Radar & Macro FX</h1>
                <p className="section-sub">
                  What Nigeria is searching, buying, and how ₦/USD moves affect import pricing.
                </p>
              </div>
              <div style={{ display: "flex", gap: 8 }}>
                <button className="btn" disabled={busy === "macro" || overview.budget.kill_switch} onClick={handleMacroScout}>
                  {busy === "macro" ? "Checking FX…" : "Refresh USD/NGN FX"}
                </button>
                <button className="btn btn-primary" disabled={busy === "search" || overview.budget.kill_switch} onClick={handleSearchScout}>
                  {busy === "search" ? "Scouting…" : "Run NG Trends Scout"}
                </button>
              </div>
            </div>

            <div className="kpi-grid">
              <div className="card">
                <div className="kpi-label">USD / NGN Rate</div>
                <div className="kpi-value">
                  {trends?.macro ? `₦${Number(trends.macro.usd_ngn_official).toLocaleString("en-NG")}` : "—"}
                </div>
                <div className="kpi-foot">
                  {trends?.macro
                    ? `7d move: ${Number(trends.macro.pct_change_7d) >= 0 ? "+" : ""}${trends.macro.pct_change_7d}% · ${trends.macro.day}`
                    : "Click Refresh USD/NGN FX to capture today's rate"}
                </div>
              </div>
              <div className="card" style={{ gridColumn: "span 2" }}>
                <div className="kpi-label">Macro Pass-Through Note</div>
                <p style={{ margin: "8px 0 0", fontSize: 14 }}>
                  {trends?.macro?.notes || "No FX snapshot recorded yet."}
                </p>
              </div>
            </div>

            <div className="card table-wrap" style={{ padding: 0 }}>
              {!trends || trends.signals.length === 0 ? (
                <div className="empty-state"><h3>No signals yet</h3></div>
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Signal</th>
                      <th>Kind</th>
                      <th>Category</th>
                      <th>Strength</th>
                      <th>Detected By</th>
                    </tr>
                  </thead>
                  <tbody>
                    {trends.signals.map((s) => (
                      <tr key={s.id}>
                        <td><strong>{s.title}</strong></td>
                        <td className="mono">{s.kind}</td>
                        <td>{s.category_hint || "—"}</td>
                        <td className="mono">{s.strength}</td>
                        <td className="mono" style={{ fontSize: 12, color: "var(--subtle)" }}>{s.detected_by}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}

        {overview && tab === "campaigns" && (
          <>
            <div className="section-head">
              <div>
                <h1>Marketing Campaigns</h1>
                <p className="section-sub">
                  Drafted automatically by the Marketing Agent after you approve high-opportunity products (max 5/week, ₦0 organic-first).
                </p>
              </div>
            </div>
            {campaigns.length === 0 ? (
              <div className="card empty-state">
                <h3>No campaign drafts yet</h3>
                <p>Approve a proposal scoring ≥ 70 in the Inbox and the Marketing Agent will draft channel copy here.</p>
              </div>
            ) : (
              <div className="stack">
                {campaigns.map((c) => (
                  <article key={c.id} className="card">
                    <div className="proposal-top">
                      <div>
                        <h2 style={{ fontSize: 17 }}>{c.title}</h2>
                        <div className="meta-line">
                          <span className="mono">{c.id}</span> · {c.channels.join(" · ")} · Budget{" "}
                          <span className="mono">{formatNgn(c.budget_ngn)}</span>
                        </div>
                      </div>
                      <span className={`status-text status-${c.status}`}>{c.status.toUpperCase()}</span>
                    </div>
                    {c.timing_note && <p style={{ fontSize: 13.5, color: "var(--muted)", marginTop: 8 }}>{c.timing_note}</p>}
                    <div className="proposal-grid">
                      <div>
                        <div className="label-sm">WhatsApp Broadcast</div>
                        <p style={{ fontSize: 13.5, margin: "0 0 12px" }}>{c.copy_drafts.whatsapp || "—"}</p>
                        <div className="label-sm">TikTok Hook</div>
                        <p style={{ fontSize: 13.5, margin: 0 }}>{c.copy_drafts.tiktok_hook || "—"}</p>
                      </div>
                      <div>
                        <div className="label-sm">X (Twitter) Post</div>
                        <p style={{ fontSize: 13.5, margin: "0 0 12px" }}>{c.copy_drafts.x_post || "—"}</p>
                        <div className="label-sm">SEO Meta</div>
                        <p style={{ fontSize: 13, margin: 0, color: "var(--muted)" }}>
                          <strong>{c.copy_drafts.seo_title}</strong> — {c.copy_drafts.seo_description}
                        </p>
                      </div>
                    </div>
                  </article>
                ))}
              </div>
            )}
          </>
        )}

        {overview && tab === "agents" && (
          <>
            <div className="section-head">
              <div>
                <h1>Agent Floor</h1>
                <p className="section-sub">
                  13-agent organisation running in Nightly Budget Mode. Pause or resume any agent individually.
                </p>
              </div>
            </div>
            <div className="card table-wrap" style={{ padding: 0 }}>
              <table>
                <thead>
                  <tr>
                    <th>Agent</th>
                    <th>Division</th>
                    <th>Schedule</th>
                    <th>Model Tier</th>
                    <th>Daily Cap</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {agents.map((a) => (
                    <tr key={a.agent_id}>
                      <td>
                        <strong>{a.display_name}</strong>
                        <div className="mono" style={{ fontSize: 12, color: "var(--subtle)" }}>{a.agent_id}</div>
                      </td>
                      <td>{a.division}</td>
                      <td>{a.schedule || "—"}</td>
                      <td className="mono">{a.model_tier}</td>
                      <td className="mono">
                        ${a.spend_today_usd.toFixed(2)} / ${Number(a.budget_daily_usd).toFixed(2)}
                      </td>
                      <td>
                        <span className={`status-text status-${a.status}`}>{a.status}</span>
                      </td>
                      <td>
                        {a.agent_id !== "agent.guardian" && (
                          <button
                            className="btn btn-sm"
                            disabled={busy === a.agent_id}
                            onClick={() => handleToggleAgent(a)}
                          >
                            {a.status === "active" ? "Pause" : "Activate"}
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}

        {overview && tab === "sources" && (
          <>
            <div className="section-head">
              <div>
                <h1>Sources & Nightly Pipeline</h1>
                <p className="section-sub">
                  Only allow-listed sources are crawled. Unchanged pages are skipped via SHA-256 hash with zero AI cost.
                </p>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
                <button className="btn" disabled={busy === "search" || overview.budget.kill_switch} onClick={handleSearchScout}>
                  {busy === "search" ? "Scouting…" : "Run Search Scout (NG Trends)"}
                </button>
                <button className="btn" disabled={busy === "digest"} onClick={handleDigest}>
                  {busy === "digest" ? "Sending…" : "Send Telegram Digest"}
                </button>
                <button className="btn btn-primary" disabled={busy === "nightly" || overview.budget.kill_switch} onClick={handleNightly}>
                  {busy === "nightly" ? "Running batch…" : "Run Nightly Batch Now"}
                </button>
              </div>
            </div>
            <div className="card table-wrap" style={{ padding: 0 }}>
              <table>
                <thead>
                  <tr>
                    <th>Source</th>
                    <th>Kind</th>
                    <th>Pages Today / Cap</th>
                    <th>Status</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {sources.map((s) => (
                    <tr key={s.id}>
                      <td>
                        <strong>{s.name}</strong>
                        <div className="mono" style={{ fontSize: 12, color: "var(--subtle)" }}>{s.base_url || s.id}</div>
                      </td>
                      <td>{s.kind}</td>
                      <td className="mono">
                        {s.pages_today} / {s.crawl_policy?.max_pages_per_day ?? "—"}
                      </td>
                      <td>
                        <span className={`status-text ${s.allowed ? "status-active" : "status-paused"}`}>
                          {s.allowed ? "allow-listed" : "disabled"}
                        </span>
                      </td>
                      <td>
                        <button
                          className="btn btn-sm"
                          disabled={busy === s.id}
                          onClick={() => handleToggleSource(s)}
                        >
                          {s.allowed ? "Disable" : "Allow-list"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        )}

        {overview && tab === "catalogue" && (
          <>
            <div className="section-head">
              <div>
                <h1>Live Catalogue</h1>
                <p className="section-sub">
                  Products approved by you and published by the Product Manager agent.
                </p>
              </div>
            </div>
            <div className="card table-wrap" style={{ padding: 0 }}>
              {products.length === 0 ? (
                <div className="empty-state">
                  <h3>No live products yet</h3>
                  <p>Approve a proposal in the Approval Inbox to see the Product Manager publish it here.</p>
                </div>
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Product</th>
                      <th>Category</th>
                      <th>Merchants</th>
                      <th>Price Range (₦)</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {products.map((p) => (
                      <tr key={p.id}>
                        <td>
                          <strong>{p.canonical_name}</strong>
                          <div className="mono" style={{ fontSize: 12, color: "var(--subtle)" }}>
                            {p.id}{p.demo ? " · demo" : ""}
                          </div>
                        </td>
                        <td>{p.category_slug}</td>
                        <td className="mono">{p.listing_count}</td>
                        <td className="mono">
                          {p.min_price_ngn === p.max_price_ngn
                            ? formatNgn(p.min_price_ngn)
                            : `${formatNgn(p.min_price_ngn)} – ${formatNgn(p.max_price_ngn)}`}
                        </td>
                        <td><span className={`status-text status-${p.status}`}>{p.status}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}

        {overview && tab === "messages" && (
          <>
            <div className="section-head">
              <div>
                <h1>Inter-Agent Audit Log</h1>
                <p className="section-sub">
                  Every message exchanged on the bus, append-only with correlation IDs.
                </p>
              </div>
              <button className="btn btn-sm" onClick={refresh}>Refresh</button>
            </div>
            <div className="card table-wrap" style={{ padding: 0 }}>
              {messages.length === 0 ? (
                <div className="empty-state">
                  <h3>No messages recorded yet</h3>
                </div>
              ) : (
                <table>
                  <thead>
                    <tr>
                      <th>Type</th>
                      <th>From → To</th>
                      <th>Correlation</th>
                      <th>Status</th>
                      <th>Time</th>
                    </tr>
                  </thead>
                  <tbody>
                    {messages.map((m) => (
                      <tr key={m.id}>
                        <td className="mono">{m.type}</td>
                        <td className="mono" style={{ fontSize: 12.5 }}>
                          {m.from_agent} → {(m.to_agents || []).join(", ") || "broadcast"}
                        </td>
                        <td className="mono" style={{ fontSize: 12.5 }}>{m.correlation_id || "—"}</td>
                        <td>
                          <span className={`status-text status-${m.status}`}>{m.status}</span>
                          {m.last_error && <div style={{ fontSize: 12, color: "var(--crimson)" }}>{m.last_error}</div>}
                        </td>
                        <td className="mono" style={{ fontSize: 12, color: "var(--subtle)" }}>
                          {new Date(m.created_at).toLocaleTimeString()}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </>
        )}
      </main>

      {toast && <div className="toast" role="status">{toast}</div>}
    </>
  );
}
