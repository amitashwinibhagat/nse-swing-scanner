# Methodology

How the NSE Swing Scanner decides what to show you.

## Overview

The scanner runs a pipeline:

1. **Universe** — the Nifty 500 list from `nsearchives.nseindia.com`.
2. **Per-stock price/volume** — yfinance `Ticker.history(period="1y")`.
3. **Per-stock fundamentals** — yfinance financials + balance sheet.
4. **Per-stock external sources** — NSE bhavcopy (delivery), Screener.in
   (holdings), NSE corporate-actions (where available), NSE/BSE surveillance
   (T-group / GSM / suspension).
5. **Shared market context** — Nifty 50 vs its 200EMA (relative-strength
   factor).
6. **Hard gates** — explicit pass/fail criteria. Fail-closed.
7. **Soft score** — weighted 0–100 from degree-of-match criteria. Used to
   rank stocks that pass the hard gates.
8. **Output** — JSON contract at `frontend/public/data/latest_scan.json`.
9. **Frontend** — Vite-built React dashboard on Netlify.

## Hard gates

Every hard gate returns `passed: bool, reason: str`. The stock passes only if
all gates pass.

| Gate | Criterion | Source | Defaults |
|---|---|---|---|
| `gate_f_score` | Piotroski F-Score ≥ MIN_F_SCORE with all 9 components available | yfinance | MIN_F_SCORE=6 |
| `gate_drawdown` | -40% ≤ pct off 52W high ≤ -15%, measured on intraday highs over a full 252-session window (partial-window names fail closed) | yfinance | -40, -15 |
| `gate_rsi` | 25 ≤ RSI(14) ≤ 40 | yfinance | 25, 40 |
| `gate_liquidity_adequacy` | real delivery ≥ ₹5cr with ADV secondary floor, or 20-session ADV ≥ ₹10cr | NSE bhavcopy / yfinance | 5_00_00_000 / 10_00_00_000 INR |
| `gate_surveillance` | not in ASM / GSM / trade-for-trade / suspension | NSE `reportASM` + NSE `sec_list.csv` | — |
| `gate_holdings` | promoter + FII + DII > 50% | Screener.in | 50% |
| `gate_corporate_actions` | no excluded action in next 30 days | NSE corporate actions | 30 days |

If any external source returns `source_failed` **or** `flag_only` ("reachable
but could not verify"), the corresponding gate fails closed — the row gets
`gate_pass: false` and the source status is visible in the JSON and the UI.
`--lenient-external-gates` is the explicit, documented opt-out.

Because a fail-closed gate makes an outage look like a quiet market, the
scanner also publishes a root-level `source_health` block:

```json
"source_health": {
  "corporate_actions": {"ok": 501, "dominant": "ok"},
  "degraded_gates": [],
  "critical_source_failed": false
}
```

`critical_source_failed` is true when a gate could not verify for the whole
universe. The workflow treats that as an incident and the dashboard renders a
"Source outage, not a quiet market" banner instead of "no top picks today".

## Soft score

Sum of weighted sub-scores in [0, 1], each in [0, 1].

| Sub-score | Source | Weight |
|---|---|---|
| `valuation_compression` | trailingPE vs 5Y avg PE | 4/17 ≈ 0.235 |
| `oversold_positioning` | RSI(14) inside [25, 40] (peaks at 27–33) | 3/17 ≈ 0.176 |
| `drawdown_sweetspot` | pct off 52W high | 2/17 ≈ 0.118 |
| `volume_capitulation` | peak down-day volume (incl. gap-downs) / 30d avg | 2/17 ≈ 0.118 |
| `quality_composite` | ROE, OPM, F-Score, D/E | 4/17 ≈ 0.235 |
| `conviction_holding` | promoter+FII+DII | 2/17 ≈ 0.118 |

In `weights-2026-11-v3`, `quality_composite` was activated with all four
balance-sheet/income inputs (ROE, operating margin, Piotroski F-Score, and
debt-to-equity, previously passing `None` for the three ratios), `_score_rsi`
was realigned to the `[25, 40]` gate window (peaking at 27–33 instead of
32–38), and `volume_capitulation` was updated to include gap-down sessions
(`Close < prev_Close`).

`support_proximity` was removed in `weights-2026-11-v2`. It scored
`1 - |pct_from_ema200| / 5`, which is **0.0 for 80% of gate-passed names**:
the gates select stocks 15–40% off their high, which in practice sit far from
the 200EMA. It also read the same input as the relative-strength multiplier, so
a name far below support was penalised twice. Its 15% was redistributed
proportionally across the other six components.

Missing inputs are excluded from the denominator (not silently zeroed).

`base_score = 100 * sum(weight_i * sub_i) / sum(weight_i over non-NaN)`

## Relative-strength penalty

**Additive**, not a multiplier:

- Stock worse than the index by more than 10pp from the 200EMA → **−15 points**
- Worse by more than 5pp → **−8 points**
- Otherwise → no change

`swing_score = base_score − relative_strength_penalty`

It was a `{0.70, 0.85, 1.0}` multiplier until `weights-2026-11-v2`. A multiplier
imposes a ceiling — `base × 0.70 ≤ 70`, so **no heavily-penalised name could
ever reach the 72 top band**, no matter how strong its components were. That was
the same structural defect that retired `support_proximity`: 13.5% of tracked
rows were excluded by arithmetic rather than by merit. Subtracting points
demotes a name in the ranking while leaving the top of the scale open. Measured
on the tracked history the top band is no worse (T+20 −0.63% additive vs −1.01%
multiplicative).

The former **1.05× "index correcting, stock tracking it" bonus was removed** in
the same release. It marked the *worst* cohort rather than the best: T+20 excess
vs Nifty was **−6.45%** at 1.05× against **−0.00%** at 1.0× and **+0.66%** at
0.70×. It rewarded "weak stock in a weak market" — a falling-knife signature,
not relative strength. Awards require evidence; there is none for a bonus.

## ATR-based targets

The frontend shows `entry_zone_low` and `entry_zone_high` (current price
minus 0.5×ATR(14)), `stop_loss` (entry midpoint minus 1.0×ATR(14)),
`target_1` (entry midpoint plus 1.5×ATR(14)), and `target_2` (entry midpoint
plus 2.5×ATR(14)). Risk-reward ratios are computed against the stop.

These are **heuristic**, not backtested. They replace the original
Fibonacci 61.8% targets which were oversized for a 15–30 day window.

## Source-status policy

Every external fetch returns a `source_status`:

- `ok` — source returned usable data
- `missing` — source is reachable, no record for this symbol/date
- `source_failed` — source was unreachable / returned an error
- `fallback_used` — primary source failed, secondary source returned data
- `flag_only` — could not confirm; scanner must flag, not auto-pass
- `not_applicable` — source does not apply for this symbol

Hard gates fail-closed on `source_failed`/`flag_only` for surveillance,
holdings, and
corporate actions. Surveillance `flag_only` does not fail the gate (we
don't know, so we don't claim the stock is restricted); the source status
is visible in the JSON/UI.

## Cache policy

| Source | TTL | Reason |
|---|---|---|
| Shareholding (Screener) | 90 days | Changes quarterly |
| Bhavcopy rollup | 12 hours | Daily, but rarely changes within a day |
| Surveillance list | 7 days | Weekly cadence |
| Corporate actions | 12 hours | Daily refresh |

The CI workflow restores `backend/cache/` between runs so cache-warm fetches
are fast on subsequent scans.

## What this is not

- Not investment advice.
- Not SEBI-registered research.
- The forward-return tracker computes T+0 from the session the snapshot
  describes. A pre-open scan (`--scan-phase pre_open`) uses the prior session,
  because its stored price is the previous close.
- Cohorts are deduped to **one per trading date**. Both daily runs currently
  complete after the close, so the am and pm snapshots describe the same
  session; counting them as independent cohorts would roughly double N and
  make every confidence interval look tighter than the data supports.
- As of the latest committed payload, **no score band has an established
  edge** (the 63+ band's T+5 mean is −0.26% with a 95% CI of −0.54%..+0.02%).
  The dashboard derives its copy from the tracker rather than asserting one.
- Not a backtested strategy — the score weights and gate thresholds are
  hand-tuned starting points, not optimized.
- Not a real-time system — the scan runs twice daily at NSE market open and
  close (IST 09:00 and 16:00).
