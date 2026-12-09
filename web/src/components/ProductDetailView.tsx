"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { formatNgn } from "@/lib/api";
import { publicApi, type PublicProductDetail } from "@/lib/publicApi";

export default function ProductDetailView({ productId }: { productId: string }) {
  const [data, setData] = useState<PublicProductDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const [channel, setChannel] = useState<"whatsapp" | "email">("whatsapp");
  const [contact, setContact] = useState("");
  const [targetPrice, setTargetPrice] = useState("");
  const [consent, setConsent] = useState(true);
  const [alertMsg, setAlertMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    publicApi
      .product(productId)
      .then((res) => {
        setData(res);
        const lowest = res.listings[0]?.price_ngn;
        if (lowest) setTargetPrice(String(Math.round(lowest * 0.92)));
      })
      .catch((e) => setError(e instanceof Error ? e.message : "Product not found"));
  }, [productId]);

  const handleAlert = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!data) return;
    setSaving(true);
    setAlertMsg(null);
    try {
      const res = await publicApi.alert({
        product_id: data.product.id,
        channel,
        contact,
        target_price_ngn: Number(targetPrice),
        ndpa_consent: consent,
      });
      setAlertMsg(`Alert saved: we'll notify you via ${channel} when ${res.product_name} drops below ${formatNgn(res.target_price_ngn)}.`);
      setContact("");
    } catch (err) {
      setAlertMsg(err instanceof Error ? err.message : "Could not save alert");
    } finally {
      setSaving(false);
    }
  };

  return (
    <>
      <header className="pub-header">
        <div className="pub-header-inner">
          <Link href="/" className="brand" style={{ textDecoration: "none", color: "var(--ink)" }}>
            <span className="coin" aria-hidden="true">₦</span>
            <span className="brand-name">Savesmi</span>
          </Link>
          <div style={{ display: "flex", gap: 10 }}>
            <Link href="/" className="btn btn-sm" style={{ textDecoration: "none" }}>← All Products</Link>
            <Link href="/#concierge" className="btn btn-sm btn-primary" style={{ textDecoration: "none" }}>Ask Savesmi AI</Link>
          </div>
        </div>
      </header>

      <main className="shell">
        {error && (
          <div className="banner-danger" role="alert">
            <span>{error}</span>
            <Link href="/" className="btn btn-sm" style={{ textDecoration: "none" }}>Back to Savesmi</Link>
          </div>
        )}

        {!data && !error && <div className="card empty-state">Loading verified Nigerian prices…</div>}

        {data && (
          <>
            <div className="section-head">
              <div>
                <div className="meta-line" style={{ marginTop: 0 }}>
                  {data.product.category_name || data.product.category_slug} · {data.region}
                  {data.product.brand ? ` · ${data.product.brand}` : ""}
                </div>
                <h1 style={{ marginTop: 4 }}>{data.product.canonical_name}</h1>
                {data.summary && <p className="section-sub">{data.summary}</p>}
              </div>
              {data.listings[0]?.price_ngn && (
                <div style={{ textAlign: "right" }}>
                  <div className="kpi-label">Lowest verified price</div>
                  <div className="price-lg" style={{ fontSize: 26, color: "var(--emerald)" }}>
                    {formatNgn(data.listings[0].price_ngn)}
                  </div>
                </div>
              )}
            </div>

            {/* Analyst Buy-Now-or-Wait Verdict */}
            {data.forecast && (
              <section className="card" style={{ marginBottom: 20 }}>
                <div className="label-sm">Savesmi Analyst Verdict</div>
                <div style={{ display: "flex", alignItems: "baseline", gap: 12, flexWrap: "wrap" }}>
                  <span className={data.forecast.verdict === "buy_now" ? "verdict-buy" : "verdict-wait"} style={{ fontSize: 16 }}>
                    {(data.forecast.verdict || "neutral").replace("_", " ").toUpperCase()}
                  </span>
                  <span className="meta-line" style={{ marginTop: 0 }}>
                    Opportunity <span className="mono">{data.forecast.opportunity_score ?? "—"}/100</span> · 30d demand:{" "}
                    {data.forecast.demand_30d_outlook || "—"} · FX sensitivity: {data.forecast.fx_sensitivity || "—"}
                  </span>
                </div>
                {data.forecast.verdict_summary && (
                  <p style={{ margin: "8px 0 0", fontSize: 14.5 }}>{data.forecast.verdict_summary}</p>
                )}
                {data.forecast.risk_flags && data.forecast.risk_flags.length > 0 && (
                  <ul className="list-plain" style={{ marginTop: 10 }}>
                    {data.forecast.risk_flags.map((rf, i) => (
                      <li key={i} className="risk-text">{rf}</li>
                    ))}
                  </ul>
                )}
              </section>
            )}

            {/* Multi-Merchant Price Comparison Table */}
            <section className="card table-wrap" style={{ padding: 0, marginBottom: 20 }}>
              <table>
                <thead>
                  <tr>
                    <th>Merchant</th>
                    <th>Price (₦)</th>
                    <th>Warranty & Condition</th>
                    <th>Last Checked</th>
                    <th>Action</th>
                  </tr>
                </thead>
                <tbody>
                  {data.listings.map((l, idx) => (
                    <tr key={l.id}>
                      <td>
                        <strong>{l.merchant}</strong>
                        {idx === 0 && <div className="good-text" style={{ fontSize: 12 }}>Lowest verified price</div>}
                      </td>
                      <td className="mono" style={{ fontWeight: 600, fontSize: 15 }}>
                        {formatNgn(l.price_ngn)}
                      </td>
                      <td>
                        {l.warranty || "Standard"} · {l.condition || "new"}
                      </td>
                      <td className="mono" style={{ fontSize: 12.5, color: "var(--subtle)" }}>
                        {l.last_seen ? new Date(l.last_seen).toLocaleDateString() : "Today"}
                      </td>
                      <td>
                        <a
                          href={`/api/public/out/${l.id}?src=product_page`}
                          target="_blank"
                          rel="noopener noreferrer"
                          className={`btn btn-sm ${idx === 0 ? "btn-primary" : ""}`}
                          style={{ textDecoration: "none" }}
                        >
                          {l.cta_label || `Buy at ${l.merchant} →`}
                        </a>
                        {l.short_slug && (
                          <div className="mono" style={{ fontSize: 11, color: "var(--subtle)", marginTop: 4 }}>
                            /go/{l.short_slug}
                          </div>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>

            <div className="two-col">
              {/* Specs & Nigerian Market Context */}
              <section className="card">
                <h2 style={{ fontSize: 17, marginBottom: 12 }}>Specs & Nigerian Market Notes</h2>
                {Object.keys(data.product.specs || {}).length > 0 && (
                  <table style={{ marginBottom: 14 }}>
                    <tbody>
                      {Object.entries(data.product.specs).map(([k, v]) => (
                        <tr key={k}>
                          <td style={{ color: "var(--muted)", width: "38%", textTransform: "capitalize" }}>{k}</td>
                          <td><strong>{v}</strong></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                {data.market_context_ng && (
                  <p style={{ fontSize: 13.5, color: "var(--muted)", marginTop: 8 }}>{data.market_context_ng}</p>
                )}
                {data.price_history.length > 0 && (
                  <div style={{ marginTop: 14 }}>
                    <div className="label-sm">Recent Price History</div>
                    <ul className="list-plain">
                      {data.price_history.slice(-7).map((pt) => (
                        <li key={pt.day} className="mono" style={{ fontSize: 13 }}>
                          {pt.day}: {formatNgn(pt.min_price_ngn)}
                          {pt.max_price_ngn !== pt.min_price_ngn ? ` – ${formatNgn(pt.max_price_ngn)}` : ""}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </section>

              {/* Price-Drop Alert Form (NDPA 2023 compliant) */}
              <section className="card">
                <h2 style={{ fontSize: 17, marginBottom: 6 }}>Set a Price-Drop Alert</h2>
                <p className="section-sub" style={{ marginBottom: 14 }}>
                  Get notified on WhatsApp or email when a vetted Nigerian store beats your target price.
                </p>
                <form onSubmit={handleAlert}>
                  <label className="field">
                    Channel
                    <select
                      className="input"
                      value={channel}
                      onChange={(e) => setChannel(e.target.value as "whatsapp" | "email")}
                    >
                      <option value="whatsapp">WhatsApp</option>
                      <option value="email">Email</option>
                    </select>
                  </label>
                  <label className="field">
                    {channel === "whatsapp" ? "WhatsApp number (+234...)" : "Email address"}
                    <input
                      required
                      className="input"
                      placeholder={channel === "whatsapp" ? "+234 801 234 5678" : "you@example.com"}
                      value={contact}
                      onChange={(e) => setContact(e.target.value)}
                    />
                  </label>
                  <label className="field">
                    Target price (₦)
                    <input
                      required
                      type="number"
                      className="input mono"
                      value={targetPrice}
                      onChange={(e) => setTargetPrice(e.target.value)}
                    />
                  </label>
                  <label style={{ display: "flex", gap: 8, alignItems: "flex-start", fontSize: 12.5, color: "var(--muted)", marginBottom: 12 }}>
                    <input
                      type="checkbox"
                      checked={consent}
                      onChange={(e) => setConsent(e.target.checked)}
                      style={{ marginTop: 3 }}
                    />
                    <span>I consent to Savesmi sending price-drop alerts under NDPA 2023 (unsubscribe anytime).</span>
                  </label>
                  <button type="submit" className="btn btn-primary" disabled={saving || !consent}>
                    {saving ? "Saving…" : "Create Price Alert"}
                  </button>
                </form>
                {alertMsg && <p style={{ fontSize: 13.5, marginTop: 12, color: "var(--emerald)" }}>{alertMsg}</p>}
              </section>
            </div>
          </>
        )}
      </main>
    </>
  );
}
