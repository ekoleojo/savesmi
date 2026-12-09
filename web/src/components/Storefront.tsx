"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { formatNgn } from "@/lib/api";
import { publicApi, type ConciergeReply, type PublicHome, type PublicProduct } from "@/lib/publicApi";

export default function Storefront() {
  const [data, setData] = useState<PublicHome | null>(null);
  const [category, setCategory] = useState<string>("");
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

  const paybackMonths = fuelMonthlyNgn > 0 ? Math.ceil(solarKitNgn / fuelMonthlyNgn) : 0;
  const threeYearSavings = Math.max(0, fuelMonthlyNgn * 36 - solarKitNgn);
  const costPerGb = planDataGb > 0 ? Math.round(planMonthlyNgn / planDataGb) : 0;

  return (
    <>
      <header className="pub-header">
        <div className="pub-header-inner">
          <Link href="/" className="brand" style={{ textDecoration: "none", color: "var(--ink)" }}>
            <span className="coin" aria-hidden="true">₦</span>
            <span className="brand-name">Savesmi</span>
          </Link>

          <nav className="pub-nav" aria-label="Primary navigation">
            <a href="#trending" className="pub-link">Trending</a>
            <a href="#categories" className="pub-link">Categories</a>
            <a href="#calculators" className="pub-link">Savings Tools</a>
            <a href="#concierge" className="pub-link">Ask Savesmi</a>
          </nav>

          <Link href="/control" className="btn btn-sm">
            Mission Control
          </Link>
        </div>
      </header>

      <section className="hero">
        <div className="hero-inner">
          <h1>Know the real price before you buy.</h1>
          <p className="hero-sub">
            Compare verified Nigerian Naira (₦) prices across trusted stores, check our Analyst&apos;s buy-now-or-wait
            verdict, and track drops automatically.
          </p>

          <form className="search-bar" onSubmit={handleSearch}>
            <input
              id="storefront-search"
              type="search"
              className="input"
              placeholder="Search phones, 5kVA solar inverters, 5G routers…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
            <button type="submit" className="btn btn-primary">Search</button>
          </form>

          <div className="fx-strip">
            {data?.macro ? (
              <>
                USD/NGN <span className="mono">{formatNgn(data.macro.usd_ngn_official)}</span> · 7d move{" "}
                <span className="mono">
                  {Number(data.macro.pct_change_7d) >= 0 ? "+" : ""}
                  {data.macro.pct_change_7d}%
                </span>{" "}
                · {data.stats.live_products} vetted products live
              </>
            ) : (
              <>Nigeria&apos;s agent-watched price intelligence · Priced transparently in ₦</>
            )}
          </div>
        </div>
      </section>

      <main className="shell">
        {error && (
          <div className="banner-danger" role="alert">
            <span>{error}</span>
            <button className="btn btn-sm" onClick={() => load(category, query)}>Retry</button>
          </div>
        )}

        {/* Categories */}
        <section id="categories" style={{ marginBottom: 32 }}>
          <div className="section-head">
            <div>
              <h2 style={{ fontSize: 20 }}>Browse Nigerian Sectors</h2>
              <p className="section-sub">Consumer goods and essential services tracked nightly.</p>
            </div>
            {category && (
              <button className="btn btn-sm" onClick={() => setCategory("")}>Show all sectors</button>
            )}
          </div>

          <div className="cat-grid">
            {(data?.categories || []).map((c) => (
              <button
                key={c.slug}
                className={`cat-btn ${category === c.slug ? "active" : ""}`}
                onClick={() => setCategory(category === c.slug ? "" : c.slug)}
              >
                <div style={{ fontWeight: 600, fontSize: 14.5, color: "var(--ink)" }}>{c.name}</div>
                <div className="meta-line" style={{ marginTop: 3 }}>
                  {c.vertical === "goods" ? "Consumer goods" : "Service plan"} ·{" "}
                  <span className="mono">{c.product_count}</span> live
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
                {category ? `Live in ${data?.categories.find((c) => c.slug === category)?.name || category}` : "Trending in Nigeria Now"}
              </h2>
              <p className="section-sub">
                Every listing is verified by Savesmi&apos;s agents and approved before publishing.
              </p>
            </div>
          </div>

          {loading && !data ? (
            <div className="card empty-state">Loading live Nigerian prices…</div>
          ) : !data || data.products.length === 0 ? (
            <div className="card empty-state">
              <h3>No live products in this view yet</h3>
              <p style={{ margin: "6px 0 14px" }}>
                Approve a queued proposal in Mission Control to publish it directly to savesmi.com.
              </p>
              <Link href="/control" className="btn btn-primary">Open Mission Control</Link>
            </div>
          ) : (
            <div className="product-grid">
              {data.products.map((p) => {
                const isPinned = pinned.some((x) => x.id === p.id);
                const verdict = p.proposal_scores?.verdict;
                const opp = p.proposal_scores?.opportunity_score;
                return (
                  <article key={p.id} className="product-card">
                    <div>
                      <div className="meta-line" style={{ marginTop: 0 }}>
                        {p.category_name || p.category_slug} · {p.merchant_count}{" "}
                        {p.merchant_count === 1 ? "merchant" : "merchants"}
                        {p.region ? ` · ${p.region}` : ""}
                      </div>
                      <h3 style={{ fontSize: 17, marginTop: 6 }}>{p.canonical_name}</h3>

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

                    <div style={{ display: "flex", gap: 8, alignItems: "center", justifyContent: "space-between", paddingTop: 10, borderTop: "1px solid var(--border)" }}>
                      <button
                        className={`btn btn-sm ${isPinned ? "btn-primary" : ""}`}
                        onClick={() => togglePin(p)}
                        disabled={!isPinned && pinned.length >= 3}
                      >
                        {isPinned ? "Pinned" : "Pin to Compare"}
                      </button>
                      <Link href={`/products/${p.id}`} className="btn btn-sm btn-primary" style={{ textDecoration: "none" }}>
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
              <h3 style={{ fontSize: 16, marginBottom: 12 }}>Broadband & 5G Cost-per-GB</h3>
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
