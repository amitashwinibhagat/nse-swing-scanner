import PerSymbolAccuracy from "./PerSymbolAccuracy.jsx";

/**
 * C2: Score-bucket hit-rate view from data/performance.json.
 * Hidden when the file is missing or empty (first weeks after B1 lands).
 *
 * Statistical honesty baked into the copy:
 *  - N shown prominently (small cohorts dominate this dataset)
 *  - Excess return vs ^NSEI (per-name, not pooled)
 *  - Explicit "descriptive" framing; not a backtest
 *  - Empty trackable state surfaces reason breakdown (P0 integrity)
 */
export default function PerformanceSection({ data }) {
  if (!data) {
    return (
      <section className="performance">
        <h3>Forward-return attribution</h3>
        <p className="na">
          Loading the outcome tracker… It is a ~6 MB payload fetched only when
          this panel is opened, so that it never blocks the dashboard.
        </p>
      </section>
    );
  }
  // Older/partial payloads may omit `meta` entirely; the old code optional-
  // chained it here and then dereferenced `data.meta.snapshots_used` below,
  // throwing a TypeError inside a collapsed panel with no error boundary.
  const meta = data.meta || {};
  if (meta.snapshots_used === 0) {
    return (
      <section className="performance">
        <h3>Forward-return attribution</h3>
        <p className="na">
          Performance data is not yet available. The outcome tracker runs weekly
          (Saturday 09:30 IST); after the first scan plus one trailing window
          (~20 trading days), per-bucket cohort stats will appear here.
        </p>
      </section>
    );
  }

  const windows = Object.keys(data.windows || {});
  const buckets = [
    ...(meta.buckets || ["74+", "70-74", "64-70", "53-64", "<53"]),
    // `unknown` holds rows with no score. It exists in the payload and was
    // silently omitted from the table.
    ...(data.windows?.["T+5"]?.buckets?.unknown?.n ? ["unknown"] : []),
  ];
  const regimes = ["risk_on", "neutral", "risk_off", "unknown"];
  const regimeLabels = {
    risk_on: "Risk-on (Nifty > +2% vs 200EMA)",
    neutral: "Neutral (±2%)",
    risk_off: "Risk-off (< −2%)",
    unknown: "Unknown",
  };
  const hasRegime = !!data.by_regime;
  const REGIME_N_FLOOR = 5;
  const HIT_RATE_N_FLOOR = 20;

  const t5Track = meta.trackable_count?.["T+5"] ?? data.windows?.["T+5"]?.trackable_count ?? 0;
  const t5Untrack = meta.untrackable_count?.["T+5"] ?? data.windows?.["T+5"]?.untrackable_count ?? 0;
  const t5Open = meta.window_not_closed_count?.["T+5"] ?? data.windows?.["T+5"]?.window_not_closed_count ?? 0;
  const anyTrackable = windows.some(
    (w) => (data.windows[w]?.trackable_count ?? 0) > 0,
  );
  const reasons = data.windows?.["T+5"]?.reasons || {};

  return (
    <section className="performance" aria-labelledby="perf-heading">
      <h3 id="perf-heading">Forward-return attribution</h3>
      <p className="perf-note">
        Per-snapshot cohorts of gate-passed names. Excess return vs Nifty 50
        over each window. N shown per cell — small cohorts dominate, treat as
        descriptive cohort statistics, not an edge.
      </p>
      <div className="perf-meta">
        <span>Snapshots: <b>{meta.snapshots_used ?? "—"}</b></span>
        <span>Total passed: <b>{meta.total_passed ?? "—"}</b></span>
        <span>Retention: <b>{data.retention_days}d</b></span>
        {meta.bucket_scheme && (
          <span>Buckets: <b>{meta.bucket_scheme}</b></span>
        )}
        {meta.cohort_policy && (
          <span title="Both daily scans run after the close, so am/pm snapshots describe the same session.">
            Cohorts: <b>{meta.cohort_policy}</b>
          </span>
        )}
        {data.generated_at && (() => {
          const d = new Date(data.generated_at);
          if (Number.isNaN(d.getTime())) return null;
          // ISO week of the tracker payload (same math as the digest CI).
          const t = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()));
          const day = t.getUTCDay() || 7;
          t.setUTCDate(t.getUTCDate() + 4 - day); // Thursday of this ISO week
          const yearStart = new Date(Date.UTC(t.getUTCFullYear(), 0, 1));
          const week = Math.ceil(((t - yearStart) / 86400000 + 1) / 7);
          const label = `${t.getUTCFullYear()}-W${String(week).padStart(2, "0")}`;
          return (
            <span>
              Weekly digest: <a href={`/digests/${label}.md`}>{label}</a>
            </span>
          );
        })()}
        <span>T+5 trackable: <b>{t5Track}</b></span>
        <span>T+5 untrackable: <b>{t5Untrack}</b></span>
        <span>T+5 not closed: <b>{t5Open}</b></span>
      </div>

      {!anyTrackable && (
        <div className="perf-alert" role="status">
          <p>
            <b>No closed outcomes yet.</b>{" "}
            {t5Open > 0 && t5Untrack === 0
              ? "Forward windows are still open — T+5 needs ~1 week after each snapshot."
              : "Outcome fetch did not resolve prices for closed windows."}
          </p>
          {Object.keys(reasons).length > 0 && (
            <p className="perf-fineprint">
              T+5 reasons:{" "}
              {Object.entries(reasons)
                .map(([k, v]) => `${k}=${v}`)
                .join(" · ")}
            </p>
          )}
        </div>
      )}

      <div className="perf-grid">
        <div className="perf-table-wrap">
          <table className="perf-table">
            <thead>
              <tr>
                <th>Window</th>
                <th>Bucket</th>
                <th>N</th>
                <th>Median</th>
                <th>Mean 95% CI</th>
                <th>Hit rate</th>
                <th>Q1</th>
                <th>Q3</th>
                <th>Untrackable</th>
              </tr>
            </thead>
            <tbody>
              {windows.flatMap((w) =>
                buckets.flatMap((b) => {
                  const cell = data.windows[w]?.buckets?.[b];
                  if (!cell || cell.n === 0) return [];
                  const showHit =
                    cell.hit_rate != null && cell.n >= HIT_RATE_N_FLOOR;
                  return [
                    <tr key={`${w}-${b}`}>
                      <td>{w}</td>
                      <td>{b}</td>
                      <td>{cell.n}</td>
                      <td className={_tone(cell.median)}>
                        {cell.median == null ? "—" : `${cell.median > 0 ? "+" : ""}${cell.median}%`}
                      </td>
                      <td className="perf-ci">
                        {cell.ci95
                          ? `${cell.ci95.low > 0 ? "+" : ""}${cell.ci95.low}% → ${cell.ci95.high > 0 ? "+" : ""}${cell.ci95.high}%`
                          : "n<30"}
                      </td>
                      <td>
                        {showHit
                          ? `${Math.round(cell.hit_rate * 100)}%`
                          : cell.n > 0
                            ? `n<${HIT_RATE_N_FLOOR}`
                            : "—"}
                      </td>
                      <td>{cell.q1 == null ? "—" : `${cell.q1}%`}</td>
                      <td>{cell.q3 == null ? "—" : `${cell.q3}%`}</td>
                      <td>{String(data.windows?.[w]?.untrackable_count ?? 0)}</td>
                    </tr>,
                  ];
                }),
              )}
            </tbody>
          </table>
        </div>
      </div>
      <p className="perf-fineprint">
        Untrackable = delisted / suspended / yfinance fetch failed. Window not
        closed = forward horizon still open (not a failure). Tracked
        separately, never silently dropped. Hit rate shown only when N ≥ {HIT_RATE_N_FLOOR}.
        Mean 95% CI is a deterministic (seeded) bootstrap interval for the
        cohort mean, shown when N ≥ 30 — a CI spanning 0 means the bucket's
        edge over Nifty is not established at this sample size. Overlapping
        T+20 windows across consecutive scans are autocorrelated —
        do not pool per-name rows.
      </p>

      {hasRegime && (
        <>
          <h4 className="perf-subhead">By market regime</h4>
          <p className="perf-note">
            Same cohorts split by the Nifty-vs-200EMA regime at scan time. A
            90-day window is roughly one regime, so treat the split as
            directional, not significant. Cells with N &lt; {REGIME_N_FLOOR}
            render as &quot;insufficient data&quot; rather than a misleading median.
          </p>
          <div className="perf-table-wrap">
            <table className="perf-table">
              <thead>
                <tr>
                  <th>Window</th>
                  <th>Regime</th>
                  <th>N</th>
                  <th>Median excess</th>
                  <th>Mean 95% CI</th>
                  <th>Hit rate</th>
                  <th>IQR</th>
                </tr>
              </thead>
              <tbody>
                {windows.flatMap((w) =>
                  regimes.flatMap((rg) => {
                    const cell = data.by_regime[w]?.[rg];
                    if (!cell || cell.n === 0) return [];
                    const insufficient = cell.n < REGIME_N_FLOOR;
                    const showHit = cell.hit_rate != null && cell.n >= HIT_RATE_N_FLOOR;
                    return [
                      <tr key={`${w}-${rg}`}>
                        <td>{w}</td>
                        <td>{regimeLabels[rg] || rg}</td>
                        <td>{cell.n}</td>
                        <td className={_tone(cell.median)}>
                          {insufficient || cell.median == null
                            ? "insufficient data"
                            : `${cell.median > 0 ? "+" : ""}${cell.median}%`}
                        </td>
                        <td className="perf-ci">
                          {cell.ci95
                            ? `${cell.ci95.low > 0 ? "+" : ""}${cell.ci95.low}% → ${cell.ci95.high > 0 ? "+" : ""}${cell.ci95.high}%`
                            : "n<30"}
                        </td>
                        <td>
                          {showHit
                            ? `${Math.round(cell.hit_rate * 100)}%`
                            : cell.n > 0
                              ? `n<${HIT_RATE_N_FLOOR}`
                              : "—"}
                        </td>
                        <td>
                          {insufficient || cell.q1 == null || cell.q3 == null
                            ? "—"
                            : `${cell.q1}% / ${cell.q3}%`}
                        </td>
                      </tr>,
                    ];
                  }),
                )}
              </tbody>
            </table>
          </div>
          <p className="perf-fineprint">
            Calibration raw material: <code>performance-per-name.json</code>
            carries the <code>per_name</code> rows (snapshot, symbol, score,
            stored score, bucket, regime, confirmation, per-window excess) —
            split from <code>performance.json</code> so the aggregate payload
            stays small. Confirmation overlay is
            A/B-label only until N is sufficient.
          </p>
        </>
      )}

      <PerSymbolAccuracy data={data} />
    </section>
  );
}

function _tone(v) {
  if (v == null) return "";
  if (v > 0) return "positive";
  if (v < 0) return "negative";
  return "";
}
