"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { formatNgn } from "@/lib/api";
import { publicApi, type ConciergeReply, type PublicHome, type PublicProduct } from "@/lib/publicApi";

const QUICK_CHIPS = [
  "Itel S25 Ultra",
  "5kVA Solar Inverter",
  "MTN 5G",
  "Starlink",
  "Laptop",
  "Generator",
];

const NIGERIAN_STATES = ["All Nigeria", "Lagos", "Abuja", "Port Harcourt", "Kano", "Ibadan"];

const TRACKED_MERCHANTS = ["Jumia", "Konga", "Slot", "Kara", "MTN", "Airtel", "Starlink"];

function SectorIcon({ slug }: { slug: string | null }) {
  const s = slug || "";
  const stroke = "#047857";
  if (s.includes("phone")) {
    return (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth="1.8" aria-hidden="true">
        <rect x="6" y="2" width="12" height="20" rx="2.5" />
        <line x1="10" y1="18.5" x2="14" y2="18.5" />
      </svg>
    );
  }
  if (s.includes("solar")) {
    return (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth="1.8" aria-hidden="true">
        <circle cx="12" cy="12" r="4" />
        <path d="M12 2v3M12 19v3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M2 12h3M19 12h3M4.9 19.1L7 17M17 7l2.1-2.1" />
      </svg>
    );
  }
  if (s.includes("gen")) {
    return (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth="1.8" aria-hidden="true">
        <polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2" />
      </svg>
    );
  }
  if (s.includes("internet")) {
    return (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth="1.8" aria-hidden="true">
        <path d="M5 12.55a11 11 0 0 1 14.08 0M8.53 16.11a6 6 0 0 1 6.95 0M12 20h.01" />
      </svg>
    );
  }
  if (s.includes("laptop")) {
    return (
      <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth="1.8" aria-hidden="true">
        <rect x="3" y="4" width="18" height="12" rx="2" />
        <path d="M2 20h20" />
      </svg>
    );
  }
  return (
    <svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke={stroke} strokeWidth="1.8" aria-hidden="true">
      <rect x="3" y="3" width="18" height="18" rx="2.5" />
      <path d="M8 12h8M12 8v8" />
    </svg>
  );
}

export default function Storefront() {
  const [data, setData] = useState<PublicHome | null>(null);
  const [category, setCategory] = useState<string>("");
  const [stateFilter, setStateFilter] = useState<string>("All Nigeria");
  const [heroMode, setHeroMode] = useState<"search" | "ask">("search");
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [query, setQuery] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  // Side-by-Side Compare Tray (pin up to 3 products)
  const [pinned, setPinned] = useState<PublicProduct[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);

  // Savings Calculator 1: Solar vs Petrol Generator Payback
  const [fuelMonthlyNgn, setFuelMonthlyNgn] = useState(95000);
  const [solarKitNgn, setSolarKitNgn] = useState(1450000);

  // Savings Calculator 2: Broadband Cost per GB
  const [planMonthlyNgn, setPlanMonthlyNgn] = useState(30000);
  const [planDataGb, setPlanDataGb] = useState(150);

  // Ask Savesmi Concierge
  const [question, setQuestion] = useState("");
  const [conciergeLoading, setConciergeLoading] = useState(false);
  const [conciergeReply, setConciergeReply] = useState<ConciergeReply | null>(null);
  const [conciergeErr, setConciergeErr] = useState<string | null>(null);

  const load = useCallback(async (cat: string, q: string) => {
    setLoading(true);
    try {
      const res = await publicApi.home(cat || undefined, q || undefined);
      setData(res);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load Savesmi catalogue");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(category, "");
  }, [category, load]);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    load(category, query);
  };

  const handleChipClick = (chip: string) => {
    setHeroMode("search");
    setQuery(chip);
    load("", chip);
    setCategory("");
  };

  const togglePin = (p: PublicProduct) => {
    setPinned((cur) => {
      if (cur.some((x) => x.id === p.id)) return cur.filter((x) => x.id !== p.id);
      if (cur.length >= 3) return cur;
      return [...cur, p];
    });
  };

  const handleAsk = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!question.trim()) return;
    setConciergeLoading(true);
    setConciergeErr(null);
    try {
      const reply = await publicApi.concierge(question.trim());
      setConciergeReply(reply);
    } catch (err) {
      setConciergeErr(err instanceof Error ? err.message : "Concierge unavailable");
    } finally {
      setConciergeLoading(false);
    }
  };

  const visibleProducts = (data?.products || []).filter((p) => {
    if (stateFilter === "All Nigeria") return true;
    const reg = (p.region || "Nigeria").toLowerCase();
    return reg.includes(stateFilter.toLowerCase()) || reg === "nigeria";
  });

  // Top verified Naira savings spreads across merchants.
  const topSavings = visibleProducts
    .filter((p) => p.min_price_ngn && p.max_price_ngn && p.max_price_ngn > p.min_price_ngn)
    .map((p) => ({ product: p, saveNgn: (p.max_price_ngn || 0) - (p.min_price_ngn || 0) }))
    .sort((a, b) => b.saveNgn - a.saveNgn)
    .slice(0, 3);

  const paybackMonths = fuelMonthlyNgn > 0 ? Math.ceil(solarKitNgn / fuelMonthlyNgn) : 0;
  const threeYearSavings = Math.max(0, fuelMonthlyNgn * 36 - solarKitNgn);
  const costPerGb = planDataGb > 0 ? Math.round(planMonthlyNgn / planDataGb) : 0;

  return (
    <>
      <header className="pub-header">
        <div className="pub-header-inner">
          <Link href="/" className="brand" aria-label="Savesmi home">
            <img src="/brand/savesmi-logo.png" alt="Savesmi" className="brand-logo" />
          </Link>

          <nav className="pub-nav" aria-label="Primary navigation">
            <a href="#trending" className="pub-link">Trending</a>
            <a href="#categories" className="pub-link">Sectors</a>
            <a href="#calculators" className="pub-link">Calculators</a>
            <a href="#how-it-works" className="pub-link">How It Works</a>
          </nav>

          <div className="pub-actions">
            <a
              href="#concierge"
              className="btn btn-sm btn-primary"
              style={{ textDecoration: "none" }}
              onClick={() => setHeroMode("ask")}
            >
              Ask Savesmi AI
            </a>
            <button
              type="button"
              className="mobile-menu-btn"
              aria-label="Toggle navigation menu"
              aria-expanded={mobileNavOpen}
              onClick={() => setMobileNavOpen((v) => !v)}
            >
              {mobileNavOpen ? "✕" : "☰"}
            </button>
          </div>
        </div>

        <nav className={`mobile-drawer ${mobileNavOpen ? "open" : ""}`} aria-label="Mobile navigation">
          <a href="#trending" className="pub-link" onClick={() => setMobileNavOpen(false)}>Trending in Nigeria</a>
          <a href="#categories" className="pub-link" onClick={() => setMobileNavOpen(false)}>Browse Sectors</a>
          <a href="#calculators" className="pub-link" onClick={() => setMobileNavOpen(false)}>Naira Savings Calculators</a>
          <a href="#how-it-works" className="pub-link" onClick={() => setMobileNavOpen(false)}>How Savesmi Verifies Prices</a>
          <a
            href="#concierge"
            className="btn btn-primary"
            style={{ textDecoration: "none", marginTop: 4 }}
            onClick={() => {
              setHeroMode("ask");
              setMobileNavOpen(false);
            }}
          >
            Ask Savesmi AI
          </a>
        </nav>
      </header>

      <section className="hero">
        <div className="hero-inner">
          <div>
            <div className="hero-eyebrow">Compare · Switch · Save — Priced in ₦</div>
            <h1>Know the real Nigerian price before you pay.</h1>
            <p className="hero-sub">
              AI agents watch Nigerian stores, telcos, online universities, and diaspora transfers nightly — giving you
              verified Naira prices and honest buy-now-or-wait verdicts.
            </p>

            <div className="fx-strip">
              <div>
                {data?.macro ? (
                  <>
                    USD/NGN <span className="mono">{formatNgn(data.macro.usd_ngn_official)}</span> · 7d{" "}
                    <span className="mono">
                      {Number(data.macro.pct_change_7d) >= 0 ? "+" : ""}
                      {data.macro.pct_change_7d}%
                    </span>{" "}
                    · {data.stats.live_products} live
                  </>
                ) : (
                  <>Agent-verified Nigerian pricing · Updated nightly</>
                )}
              </div>

              <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
                <span>City:</span>
                <select
                  aria-label="Filter by Nigerian city or state"
                  value={stateFilter}
                  onChange={(e) => setStateFilter(e.target.value)}
                >
                  {NIGERIAN_STATES.map((st) => (
                    <option key={st} value={st}>{st}</option>
                  ))}
                </select>
              </label>
            </div>
          </div>

          <div className="hero-console">
            <div className="hero-mode-tabs" role="tablist" aria-label="Search or Ask Savesmi">
              <button
                role="tab"
                aria-selected={heroMode === "search"}
                className={`hero-mode-btn ${heroMode === "search" ? "active" : ""}`}
                onClick={() => setHeroMode("search")}
              >
                Compare Prices
              </button>
              <button
                role="tab"
                aria-selected={heroMode === "ask"}
                className={`hero-mode-btn ${heroMode === "ask" ? "active" : ""}`}
                onClick={() => setHeroMode("ask")}
              >
                Ask Savesmi AI
              </button>
            </div>

            {heroMode === "search" ? (
              <form className="search-bar" onSubmit={handleSearch}>
                <input
                  id="storefront-search"
                  type="search"
                  className="input"
                  placeholder="Phones, 5kVA solar, Miva, LemFi…"
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                />
                <button type="submit" className="btn btn-primary">Search</button>
              </form>
            ) : (
              <form className="search-bar" onSubmit={handleAsk}>
                <input
                  id="hero-concierge-input"
                  type="text"
                  className="input"
                  placeholder="e.g. Best app to send money to Nigeria?"
                  value={question}
                  onChange={(e) => setQuestion(e.target.value)}
                />
                <button type="submit" className="btn btn-primary" disabled={conciergeLoading}>
                  {conciergeLoading ? "…" : "Ask"}
                </button>
              </form>
            )}

            {heroMode === "ask" && conciergeReply && (
              <div style={{ marginTop: 12, paddingTop: 12, borderTop: "1px solid var(--border)" }}>
                <p style={{ margin: 0, fontSize: 13.5 }}>{conciergeReply.answer}</p>
                {conciergeReply.recommended.length > 0 && (
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
                    {conciergeReply.recommended.map((rp) => (
                      <Link key={rp.id} href={`/products/${rp.id}`} className="btn btn-sm btn-primary" style={{ textDecoration: "none" }}>
                        {rp.canonical_name.slice(0, 26)}…
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div className="chips-row" aria-label="Popular Nigerian searches">
              {QUICK_CHIPS.map((chip) => (
                <button key={chip} type="button" className="chip-btn" onClick={() => handleChipClick(chip)}>
                  {chip}
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Merchant Trust Strip */}
      <div className="trust-strip">
        <div className="trust-strip-inner">
          <span>Tracked nightly across vetted Nigerian merchants &amp; telcos:</span>
          <div className="merchants-list">
            {TRACKED_MERCHANTS.map((m) => (
              <span key={m}>{m}</span>
            ))}
          </div>
        </div>
      </div>

      <main className="shell">
        {error && (
          <div className="banner-danger" role="alert">
            <span>{error}</span>
            <button className="btn btn-sm" onClick={() => load(category, query)}>Retry</button>
          </div>
        )}

        {/* Biggest Verified Naira Savings Rail */}
        {topSavings.length > 0 && (
          <section style={{ marginBottom: 28 }} aria-label="Biggest verified savings">
            <div className="label-sm">Biggest Verified Naira Spreads Today</div>
            <div className="savings-rail">
              {topSavings.map(({ product, saveNgn }) => (
                <Link key={product.id} href={`/products/${product.id}`} className="savings-card">
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 14 }}>{product.canonical_name}</div>
                    <div className="meta-line" style={{ marginTop: 2 }}>
                      From <span className="mono">{formatNgn(product.min_price_ngn)}</span> · {product.merchant_count} stores
                    </div>
                  </div>
                  <div className="savings-amount">Save {formatNgn(saveNgn)}</div>
                </Link>
              ))}
            </div>
          </section>
        )}

        {/* Categories */}
        <section id="categories" style={{ marginBottom: 32 }}>
          <div className="section-head">
            <div>
              <h2 style={{ fontSize: 20 }}>Browse Nigerian Sectors</h2>
              <p className="section-sub">Consumer goods and essential services tracked nightly.</p>
            </div>
            {(category || query) && (
              <button
                className="btn btn-sm"
                onClick={() => {
                  setCategory("");
                  setQuery("");
                  load("", "");
                }}
              >
                Reset filters
              </button>
            )}
          </div>

          <div className="cat-grid">
            {(data?.categories || []).map((c) => (
              <button
                key={c.slug}
                className={`cat-btn ${category === c.slug ? "active" : ""}`}
                onClick={() => setCategory(category === c.slug ? "" : c.slug)}
              >
                <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                  <SectorIcon slug={c.slug} />
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 14, color: "var(--ink)" }}>{c.name}</div>
                    <div className="meta-line" style={{ marginTop: 1, fontSize: 12 }}>
                      <span className="mono">{c.product_count}</span> live
                    </div>
                  </div>
                </div>
              </button>
            ))}
          </div>
        </section>

        {/* Trending / Live Products */}
        <section id="trending" style={{ marginBottom: 42 }}>
          <div className="section-head">
            <div>
              <h2 style={{ fontSize: 20 }}>
                {category
                  ? `Live in ${data?.categories.find((c) => c.slug === category)?.name || category}`
                  : "Trending in Nigeria Now"}
              </h2>
              <p className="section-sub">
                Every listing is verified by Savesmi&apos;s agents and checked against Nigerian market prices.
              </p>
            </div>
          </div>

          {loading && !data ? (
            <div className="card empty-state">Loading live Nigerian prices…</div>
          ) : visibleProducts.length === 0 ? (
            <div className="card empty-state">
              <h3>No live listings match this filter yet</h3>
              <p style={{ margin: "6px 0 14px" }}>
                Try another sector, switch location to All Nigeria, or ask Savesmi AI what you&apos;re shopping for.
              </p>
              <button
                className="btn btn-primary"
                onClick={() => {
                  setCategory("");
                  setQuery("");
                  setStateFilter("All Nigeria");
                  load("", "");
                }}
              >
                View All Sectors
              </button>
            </div>
          ) : (
            <div className="product-grid">
              {visibleProducts.map((p) => {
                const isPinned = pinned.some((x) => x.id === p.id);
                const verdict = p.proposal_scores?.verdict;
                const opp = p.proposal_scores?.opportunity_score;
                const saveSpread =
                  p.min_price_ngn && p.max_price_ngn && p.max_price_ngn > p.min_price_ngn
                    ? p.max_price_ngn - p.min_price_ngn
                    : 0;
                return (
                  <article key={p.id} className="product-card">
                    <div>
                      <div className="product-thumb">
                        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
                          <SectorIcon slug={p.category_slug} />
                          <div>
                            <div style={{ fontSize: 12, fontWeight: 600, color: "var(--ink)" }}>
                              {p.brand || p.category_name || "Verified"}
                            </div>
                            <div style={{ fontSize: 11.5, color: "var(--subtle)" }}>
                              {p.price_checked_at
                                ? `Checked ${new Date(p.price_checked_at).toLocaleDateString()}`
                                : "Verified today"}
                            </div>
                          </div>
                        </div>
                        {saveSpread > 0 && <span className="save-tag">Save {formatNgn(saveSpread)}</span>}
                      </div>

                      <div className="meta-line" style={{ marginTop: 0 }}>
                        {p.category_name || p.category_slug} · {p.merchant_count}{" "}
                        {p.merchant_count === 1 ? "merchant" : "merchants"}
                        {p.region ? ` · ${p.region}` : ""}
                      </div>
                      <h3 style={{ fontSize: 17, marginTop: 5 }}>{p.canonical_name}</h3>

                      <div className="price-lg" style={{ marginTop: 10 }}>
                        {p.min_price_ngn === p.max_price_ngn
                          ? formatNgn(p.min_price_ngn)
                          : `${formatNgn(p.min_price_ngn)} – ${formatNgn(p.max_price_ngn)}`}
                      </div>

                      {verdict && (
                        <div style={{ marginTop: 6 }}>
                          <span className={verdict === "buy_now" ? "verdict-buy" : "verdict-wait"}>
                            Analyst: {verdict.replace("_", " ").toUpperCase()}
                          </span>
                          {opp ? <span className="meta-line"> · Score {opp}/100</span> : null}
                        </div>
                      )}
                    </div>

                    <div
                      style={{
                        display: "flex",
                        gap: 8,
                        alignItems: "center",
                        justifyContent: "space-between",
                        paddingTop: 10,
                        borderTop: "1px solid var(--border)",
                      }}
                    >
                      <button
                        className={`btn btn-sm ${isPinned ? "btn-primary" : ""}`}
                        onClick={() => togglePin(p)}
                        disabled={!isPinned && pinned.length >= 3}
                      >
                        {isPinned ? "Pinned" : "Pin to Compare"}
                      </button>
                      <Link
                        href={`/products/${p.id}`}
                        className="btn btn-sm btn-primary"
                        style={{ textDecoration: "none" }}
                      >
                        Compare Prices →
                      </Link>
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </section>

        {/* Nigerian Naira Savings Calculators */}
        <section id="calculators" style={{ marginBottom: 42 }}>
          <div className="section-head">
            <div>
              <h2 style={{ fontSize: 20 }}>Nigerian Naira Savings Calculators</h2>
              <p className="section-sub">Check real payback before committing your Naira.</p>
            </div>
          </div>

          <div className="calc-grid">
            <div className="card">
              <h3 style={{ fontSize: 16, marginBottom: 12 }}>Solar Inverter vs. Petrol Generator</h3>
              <label className="field">
                Monthly generator petrol + servicing (₦)
                <input
                  type="number"
                  className="input mono"
                  value={fuelMonthlyNgn}
                  onChange={(e) => setFuelMonthlyNgn(Math.max(0, Number(e.target.value)))}
                />
              </label>
              <label className="field">
                Complete solar + inverter kit cost (₦)
                <input
                  type="number"
                  className="input mono"
                  value={solarKitNgn}
                  onChange={(e) => setSolarKitNgn(Math.max(0, Number(e.target.value)))}
                />
              </label>
              <div className="calc-result">
                Payback in <strong className="mono">{paybackMonths} months</strong> · Est. 3-year net savings{" "}
                <strong className="mono">{formatNgn(threeYearSavings)}</strong>
              </div>
            </div>

            <div className="card">
              <h3 style={{ fontSize: 16, marginBottom: 12 }}>Broadband &amp; 5G Cost-per-GB</h3>
              <label className="field">
                Monthly data / fibre plan cost (₦)
                <input
                  type="number"
                  className="input mono"
                  value={planMonthlyNgn}
                  onChange={(e) => setPlanMonthlyNgn(Math.max(0, Number(e.target.value)))}
                />
              </label>
              <label className="field">
                Monthly data allowance (GB)
                <input
                  type="number"
                  className="input mono"
                  value={planDataGb}
                  onChange={(e) => setPlanDataGb(Math.max(1, Number(e.target.value)))}
                />
              </label>
              <div className="calc-result">
                Effective rate: <strong className="mono">{formatNgn(costPerGb)} / GB</strong> · Annual spend{" "}
                <strong className="mono">{formatNgn(planMonthlyNgn * 12)}</strong>
              </div>
            </div>
          </div>
        </section>

        {/* How Savesmi Verifies Prices */}
        <section id="how-it-works" style={{ marginBottom: 42 }}>
          <div className="section-head">
            <div>
              <h2 style={{ fontSize: 20 }}>How Savesmi Verifies Nigerian Prices</h2>
              <p className="section-sub">Built for transparency in a market full of grey imports and stale quotes.</p>
            </div>
          </div>
          <div className="how-grid">
            <div className="card">
              <div className="label-sm">01 · Nightly Agent Tracking</div>
              <h3 style={{ fontSize: 16, marginBottom: 6 }}>Real Naira prices, timestamped</h3>
              <p style={{ margin: 0, fontSize: 13.5, color: "var(--muted)" }}>
                Our scouting agents check vetted Nigerian merchants and daily USD/NGN FX rates every night so you see when each price was verified.
              </p>
            </div>
            <div className="card">
              <div className="label-sm">02 · Buy-Now-or-Wait Verdicts</div>
              <h3 style={{ fontSize: 16, marginBottom: 6 }}>FX &amp; warranty risk flags</h3>
              <p style={{ margin: 0, fontSize: 13.5, color: "var(--muted)" }}>
                Our Analyst weighs Naira exchange pressure, seasonality, and merchant spreads to flag grey-market risks and tell you whether to buy now or wait.
              </p>
            </div>
            <div className="card">
              <div className="label-sm">03 · Independent &amp; Transparent</div>
              <h3 style={{ fontSize: 16, marginBottom: 6 }}>FCCPC &amp; NDPA 2023 aligned</h3>
              <p style={{ margin: 0, fontSize: 13.5, color: "var(--muted)" }}>
                Merchant rankings sort strictly by verified lowest price. Any sponsored placement is clearly labelled, and price alerts require explicit consent.
              </p>
            </div>
          </div>
        </section>

        {/* Ask Savesmi Concierge */}
        <section id="concierge">
          <div className="concierge-box">
            <h2 style={{ fontSize: 20 }}>Ask Savesmi</h2>
            <p className="section-sub" style={{ marginBottom: 14 }}>
              Our Concierge answers using only verified, approved products in the Savesmi catalogue — never invented prices.
            </p>
            <form className="search-bar" style={{ maxWidth: "100%" }} onSubmit={handleAsk}>
              <input
                id="concierge-input"
                type="text"
                className="input"
                placeholder="e.g. Which smartphone under ₦250,000 has the best verified price right now?"
                value={question}
                onChange={(e) => setQuestion(e.target.value)}
              />
              <button type="submit" className="btn btn-primary" disabled={conciergeLoading}>
                {conciergeLoading ? "Checking…" : "Ask"}
              </button>
            </form>

            {conciergeErr && <p style={{ color: "var(--crimson)", fontSize: 13.5, marginTop: 10 }}>{conciergeErr}</p>}

            {conciergeReply && (
              <div style={{ marginTop: 16, paddingTop: 14, borderTop: "1px solid var(--border)" }}>
                <p style={{ margin: 0, fontSize: 14.5 }}>{conciergeReply.answer}</p>
                {conciergeReply.follow_up_tip && (
                  <p style={{ margin: "6px 0 0", fontSize: 13, color: "var(--muted)" }}>
                    Tip: {conciergeReply.follow_up_tip}
                  </p>
                )}
                {conciergeReply.recommended.length > 0 && (
                  <div style={{ display: "flex", gap: 10, flexWrap: "wrap", marginTop: 12 }}>
                    {conciergeReply.recommended.map((rp) => (
                      <Link
                        key={rp.id}
                        href={`/products/${rp.id}`}
                        className="btn btn-sm"
                        style={{ textDecoration: "none" }}
                      >
                        {rp.canonical_name} · <span className="mono">{formatNgn(rp.min_price_ngn)}</span>
                      </Link>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        </section>
      </main>

      <footer className="site-footer">
        <div className="footer-inner">
          <div>
            <div className="brand" style={{ marginBottom: 10 }}>
              <img src="/brand/savesmi-favicon.png" alt="Savesmi" className="brand-icon" />
              <span className="brand-name" style={{ color: "#ffffff" }}>Savesmi</span>
            </div>
            <p style={{ margin: 0, fontSize: 13, color: "#94a3b8", maxWidth: 340 }}>
              Nigeria&apos;s AI-watched price comparison and market intelligence platform. Compare. Switch. Save.
            </p>
          </div>
          <div>
            <div className="footer-heading">Sectors</div>
            <a href="#categories" className="footer-link">Smartphones &amp; Laptops</a>
            <a href="#categories" className="footer-link">Solar &amp; Inverters</a>
            <a href="#categories" className="footer-link">Internet, 5G &amp; Fibre</a>
            <a href="#calculators" className="footer-link">Naira Savings Calculators</a>
          </div>
          <div>
            <div className="footer-heading">Trust &amp; Governance</div>
            <a href="#how-it-works" className="footer-link">How we verify prices</a>
            <span className="footer-link">Affiliate disclosure: outbound links may earn a commission at no extra cost to you.</span>
            <Link href="/control" className="footer-link">Staff &amp; Operations</Link>
          </div>
        </div>
        <div className="footer-bottom">
          <span>© {new Date().getFullYear()} Savesmi (savesmi.com) · Priced in Nigerian Naira (₦)</span>
          <span>NDPA 2023 &amp; FCCPC transparency aligned</span>
        </div>
      </footer>

      {/* Floating Compare Tray */}
      {pinned.length > 0 && (
        <div className="compare-tray" role="region" aria-label="Side-by-side compare tray">
          <span style={{ fontSize: 13.5 }}>
            <strong>{pinned.length}/3</strong> pinned: {pinned.map((p) => p.canonical_name).join(" · ")}
          </span>
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn btn-sm btn-primary" onClick={() => setCompareOpen(true)}>
              Compare Side-by-Side
            </button>
            <button className="btn btn-sm" onClick={() => setPinned([])}>Clear</button>
          </div>
        </div>
      )}

      {/* Side-by-Side Compare Modal */}
      {compareOpen && (
        <div className="modal-backdrop" onClick={() => setCompareOpen(false)}>
          <div className="modal-card" onClick={(e) => e.stopPropagation()}>
            <div className="section-head">
              <h2 style={{ fontSize: 19 }}>Side-by-Side Comparison</h2>
              <button className="btn btn-sm" onClick={() => setCompareOpen(false)}>Close</button>
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Attribute</th>
                    {pinned.map((p) => <th key={p.id}>{p.canonical_name}</th>)}
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td>Lowest Price</td>
                    {pinned.map((p) => <td key={p.id} className="mono"><strong>{formatNgn(p.min_price_ngn)}</strong></td>)}
                  </tr>
                  <tr>
                    <td>Merchants</td>
                    {pinned.map((p) => <td key={p.id} className="mono">{p.merchant_count}</td>)}
                  </tr>
                  <tr>
                    <td>Analyst Verdict</td>
                    {pinned.map((p) => (
                      <td key={p.id}>
                        {(p.proposal_scores?.verdict || "—").replace("_", " ").toUpperCase()}
                      </td>
                    ))}
                  </tr>
                  <tr>
                    <td>Specs</td>
                    {pinned.map((p) => (
                      <td key={p.id} style={{ fontSize: 12.5 }}>
                        {Object.entries(p.specs || {}).map(([k, v]) => (
                          <div key={k}><strong>{k}:</strong> {v}</div>
                        ))}
                      </td>
                    ))}
                  </tr>
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
