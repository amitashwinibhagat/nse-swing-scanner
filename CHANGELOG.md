# Changelog

## 1.8.3 — Signal accuracy, penalty recovery, and regime-aware forecasts

### Signal & scoring (`weights-2026-11-v3`)

- **Full `quality_composite` activation**: `backend/fscore.py` now extracts
  `roe`, `opm`, and `de_ratio` from the already-fetched financial statements
  (with negative-equity guards), and `backend/scanner.py` passes them to
  `_score_quality()` instead of `None`. Bumped `fscore` cache key to `:v2`.
- **Aligned `_score_rsi` curve**: Realigned `_score_rsi` with the `[25, 40]`
  gate window (peaking at `[27, 33]`, tapering to `0.6` at `25` and `0.0` at
  `40`), eliminating the inversion where `RSI=40` outscored `RSI=28`.
- **Gap-down capitulation volume**: `backend/technicals.py` now counts
  `Close < prev_Close` alongside `Close < Open` in `volume_surge_factor` and
  reuses `rsi_series`. Bumped technicals cache key to `:v5`.

### Attribution & feedback loop integrity

- **Additive RS penalty recovery**: `snapshot_writer.py` now persists
  `base_score` and `relative_strength_penalty`. `performance.py` and
  `evaluate_feedback.py` recover the true additive penalty on `weights-2026-11-v2+`
  rows instead of misclassifying `mcf > 0.70` as `-8` (+7.0 score inflation) or
  applying `market_factor` multiplicatively in shadow re-scoring.
- **Cross-sectional & regime-split ICs**: `evaluate_feedback.py` now computes
  per-snapshot-date mean rank ICs (Fama-MacBeth) and regime-split ICs
  (`neutral`, `risk_off`, `risk_on`), and reads `BUCKET_ORDER[0]` dynamically
  in `PROMOTION_CHECKLIST`.

### Regime-aware dashboard

- `scanData.js`, `scanPlan.js`, `App.jsx`, and `PerformanceSection.jsx` now
  surface `neutral` vs `risk_off` tracker evidence, warn on `risk_off`
  headwinds, and display `Mean 95% CI` and `Hit rate` in the regime table.

## 1.8.2 — The scheduler fires

A one-shot probe function was deployed and left to run at a real scheduled
minute, to test the fix in 1.8.1 rather than trust it.

| Stage | Observed |
|---|---|
| Netlify scheduled invocation | `11:43:03.973Z` against a `43 11 9 11 *` cron |
| Dispatch to GitHub | HTTP 204, **first attempt**, no retry |
| Workflow queued | `11:43:07Z` (`repository_dispatch`) |
| Resolver | `source=external-scheduler`, `window_utc=10:30`, `skip=false` |
| Scan | `11:43:07Z` → `11:46:16Z`, committed `11:45:47Z` |
| `scan_status.json` | `schedule_source=external-scheduler`, `drift_minutes=75` |
| Live site | 10 passes, 0 degraded gates |

`drift_minutes=75` is a test artefact: the probe deliberately forced a re-run of
the already-covered 10:30 window at 11:43. A normal tick fires seconds after
its window. The probe has been removed.

### Added

- `client_payload.force` bypasses duplicate suppression for a deliberate re-run
  while keeping window attribution, so a forced run is still reported as
  `external-scheduler` with an honest drift rather than being relabelled
  "manual". Exposed as `runScheduledWindow(window, { force: true })` and
  `GH_PAYLOAD_FORCE` in the workflow.

## 1.8.1 — Re-score history, and the scheduler that never fired

### Why

Two problems surfaced after 1.8.0 shipped, both from checking the live system
rather than the tests.

**1. The punctual scheduler had never delivered a single run.**

It fired on time on every tick — the function logs show `03:30:40`,
`10:30:37` — and failed every time with HTTP 422:

```
dispatch-scan: giving up dispatching window 03:30 after 3 attempts
Error: HTTP 422
{"message":"Invalid request. \"client_payload\" is not a permitted key."}
```

`dispatch-scan.mjs` posted to `/actions/workflows/scan.yml/dispatches`, which is
the **workflow_dispatch** endpoint: it takes `ref` and `inputs` and rejects
`client_payload`. Only `/repos/{owner}/{repo}/dispatches` — the
**repository_dispatch** endpoint — accepts it. Verified against the live API:
the first returns 422 for that body, the second returns 204 and queues a run
immediately. The retry loop then burned three attempts on a permanent error and
logged a generic "status 422", so GitHub's actual explanation never reached a
human.

Fixed: correct endpoint, `event_type: "scheduled-scan"`, and 422 added to the
non-retryable set with GitHub's message surfaced.

**2. The band series was mixing two score scales.**

Snapshots persist the `swing_score` published at scan time. After 1.8.0 changed
the score, the tracker kept bucketing those *stored* numbers with the *new*
cuts — so 2026-10-26's passing cohort, which had 19 names that should land in
the top band, produced only 6. Re-bucketing that one cohort pushed **54 of 100
names into `<53`** purely because their stored scores were ~7 points adrift.

Fixed: `score_under_current_scheme()` re-scores every historical row from its
stored `sub_scores` under the current `WEIGHTS` and additive penalty, so the
whole series is on one scale. `per_name[].score` is now the re-scored value and
`stored_score` keeps what the scan actually published. Retired components are
ignored automatically because the loop iterates `WEIGHTS`.

Effect on the committed payload: the 74+ band went from n=122 / T+5 −1.28% to
**n=520 / T+5 −0.39%**, and 2026-10-26's cohort now selects 19% at the top band
against the 18.4% the cut was calibrated for.

**3. `generate_digest.py` still had the pass_v3 bands hardcoded.**

It filtered rows with a local `BUCKET_ORDER = ["63+", "60-63", ...]`. After the
pass_v4 recalibration no row matched, so `band_tables` returned empty and the
weekly digest printed "nothing to digest" — a silent failure that would have
stopped the public digest without any error. It now imports `BUCKET_ORDER` from
`performance`, so the labels cannot drift again.

**4. `performance.json` shipped 2.2 MB that one collapsed panel used.**

`per_name` was 70% of the payload. It is now split into
`performance-per-name.json`, fetched only when the per-symbol lookup runs:
**3.17 MB → 94 KB** for the payload every visitor downloads, with no loss of
detail. `load_per_name_rows()` reads the companion with a fallback to an
embedded array, so older payloads and fixtures keep working.

### Changed

- `performance.py` imports `WEIGHTS` and the penalty constants from `settings`,
  so the tracker cannot drift from the scanner.
- `meta.score_rescoring` documents the policy; `meta.scan_phases` records which
  T+0 anchoring was used.
- `resolve_schedule_context.py` warns when a `repository_dispatch` arrives with
  no `client_payload.window` — a wiring fault that otherwise yields a scan with
  no healthcheck, no snapshot slot and no drift attribution.
- Regenerated `performance.json` (3.2 MB, 66 cohorts, pass_v4 bands).

## 1.8.0 — The score measured its own selection, and lost

### Why

The dashboard showed zero top picks on a day when 14 names had passed all seven
gates. Investigating that turned up two real defects in the scoring formula, not
in the gates.

**1. `support_proximity` was a constant, not a signal.**

It scored `1 - |pct_from_ema200| / 5`, i.e. 0 beyond 5% from the 200EMA. But the
gates select names 15–40% off their high, and in practice those sit far from the
200EMA. Measured across all 5,796 tracked rows: **0.0 in 80% of cases**, mean
0.09, rank IC negative at every window (−0.010 / −0.011 / −0.028). It also read
the same input as the relative-strength multiplier, so a name far below support
was penalised twice.

Its effect was structural rather than gradual. With support at 0 the best
attainable base score was 85, and `85 × 0.70 = 59.5` — below the 63 shortlist
cut. **14.3% of all tracked rows were arithmetically incapable of ever being a
top pick**, no matter how strong their other six components were.

**2. The 1.05 "index correcting" bonus marked the worst cohort.**

The relative-strength factor awarded 1.05× when the index was below −5% and the
stock was tracking it. Realised excess vs Nifty:

| RS multiplier | T+20 | T+5 |
|---|---|---|
| 1.05 (bonus) | **−6.45%** (n=192) | **−0.95%** |
| 1.00 | −0.00% (n=1352) | +0.18% |
| 0.70 (penalty) | +0.66% (n=531) | −0.45% |

It was rewarding "weak stock in a weak market" — a falling-knife signature.
Awards now require evidence, and there is none for a bonus.

### Changed

- `WEIGHTS` is now six components; `support_proximity`'s 15% was redistributed
  **proportionally** across the rest (each keeps its relative weight) rather
  than handed to the strongest one — in-sample IC weighting is the overfit the
  promotion checklist forbids. Exact values are `n/17` so the sum is exactly 1.0.
- `relative_strength_factor` is penalty-only **and additive**: −15 points beyond
  −10pp vs the index, −8 points beyond −5pp. The multiplier form was replaced
  because it imposed a score ceiling — `base × 0.70 ≤ 70`, so the top band was
  arithmetically unreachable for **13.5% of tracked rows**. That is the same
  structural defect that retired `support_proximity`, and it was only visible
  after that one was fixed. The top band is no worse under the additive form
  (T+20 −0.63% vs −1.01%).
- `SCORE_VERSION` → `weights-2026-11-v2`. Every row is stamped, so the tracker
  can attribute the regime change to a date.
- **Band scheme `pass_v3` → `pass_v4`.** The two changes lifted the whole score
  distribution by ~7 points, so keeping 63 would have reclassified 38.6% of the
  universe as "top" instead of the 18.4% the band was calibrated to select. The
  new cuts are the old bands re-expressed with the same selection share —
  63→74, 60→70, 55→64, 45→53 — not new thresholds:

  | band | selects | T+5 excess | vs old band |
  |---|---|---|---|
  | 74+ (was 63+) | 18.4% | −0.25% | −0.26% |
  | 70-74 | 25.3% | −0.47% | |
  | 64-70 | 39.8% | −0.27% | |
  | 53-64 | 70.4% | −0.39% | |

  The top band's measured outcome is unchanged, which is the point: this
  re-scores the same names, it does not invent an edge. It still has **no
  established edge**, and the dashboard still says so.

### Added

- `check_cron_consistency.py` now also asserts that the frontend's hardcoded
  top band (`picks.js`) matches `performance.BUCKET_BANDS[0]` — the dashboard
  cannot import Python, so the mirror can only be verified mechanically.
- Tests pinning: the retired component is gone from `WEIGHTS` and from the JSON
  contract's `sub_scores`, `SCORE_VERSION` matches the weights, the frontend
  mirrors every band, and the band cut-offs preserve the v3 selection share.
- `BUCKET_ORDER` is the single source of truth for band labels; the feedback
  report's `top_band_lift` no longer hardcodes `"63+"`.

### Note on today's zero

On 2026-11-06 the Nifty sat **+3.0% above** its 200EMA with a median RSI of
53.7 — only 54 of 491 names were in the 25–40 RSI gate. The 14 survivors sit
14–18% *below* their 200EMA, which is precisely the configuration the
relative-strength penalty targets, and the top band was calibrated in a −6.1%
regime. Historically the shortlist is empty in
1 of 112 scans, and this was that scan. The recalibration does not change that
arithmetic; the "On deck" fallback is what makes the page useful on such days.
See the entry below.

## 1.7.0 — Correctness pass: the zero-PASS outage, dead CI, and the missing edge

### Why

Three defects shipped to production at once and none of them announced itself:

1. **The product published zero picks for 16 consecutive scans** (2026-10-27 →
   2026-11-05). The corporate-actions adapter called NSE's endpoint without the
   `index`/`from_date`/`to_date` parameters it requires (NSE answers `200` with
   the body `Missing index`), and its date parser only accepted ISO while NSE
   publishes `06-Nov-2026`. Fail-closed made an outage indistinguishable from a
   quiet market.
2. **CI had created zero jobs since 2026-10-27** — one stray space in `ci.yml`
   made the file invalid YAML, so no test, guard or build ever ran.
3. **The dashboard claimed an edge its own tracker refutes.** The 1.6.0 copy was
   true on 2026-09-08 (n=96, T+5 +3.76%). The committed payload now shows 63+ at
   **−0.26% (CI −0.54..+0.02)** at T+5 and **−0.96%** at T+20.

### Fixed — the schedule (this is the part that needed a new trigger)

GitHub Actions `schedule` on this repo is not "approximately on time": measured
over 45 scheduled runs the median delay was **5.4 h**, 37/45 started more than
4 h late, worst 10 h. A cron cannot fire *early*, so the run that landed at
11:16 UTC was the 03:30 cron. Net effect: the "09:00 IST" scan completed around
16:45 IST — **after the 15:30 close** — and the dashboard served the previous
close for the whole session.

- **The punctual trigger is now Netlify Scheduled Functions**
  (`frontend/netlify/functions/scheduled-scan-{morning,evening}.mjs`), which run
  on Netlify's own UTC scheduler and dispatch `scan.yml` via
  `repository_dispatch`, naming the window in `client_payload`. They fail loudly
  when `GITHUB_DISPATCH_TOKEN` is missing rather than silently no-opping.
- **The GitHub crons stay as a fallback**, so a Netlify outage still produces a
  (late) scan.
- **Duplicate suppression** (`backend/scripts/resolve_schedule_context.py`):
  both triggers can fire for the same window, so the workflow skips itself when
  the last committed scan is already newer than the window occurrence. It never
  skips when the last scan is missing or unreadable.
- **Adaptive staleness**: 90 minutes for a punctual run, 8 h for the cron
  fallback, carried in `scan_status.json` as `stale_after_minutes` +
  `schedule_source`. The watchdog reads the same value (capped at 45 min on the
  punctual path) instead of a fixed 30.
- **Pre-open T+0**: now that the morning run really is pre-open, its stored
  price is the *previous* close. `performance.infer_scan_phase()` derives this
  per snapshot from `generated_at`, so morning cohorts anchor T+0 to the prior
  session instead of silently shifting a day.
- `check_cron_consistency.py` now also validates `netlify.toml`'s function
  schedules and each module's inline `config.schedule` against
  `SCAN_WINDOWS_UTC` — the schedule now lives in three files and would otherwise
  drift silently.
- The inline Python heredoc for schedule resolution was extracted into
  `scripts/resolve_schedule_context.py` so `check_workflow_scripts.py` covers it
  and it can be unit-tested.

### Follow-up found by the first real CI run (same day)

- **`--lenient-external-gates` did not cover the corporate-actions gate.** NSE
  blocks `/api/corporates-corporateActions` from GitHub Actions egress (Akamai;
  it works from a residential IP), so the flag that exists precisely for that
  situation left this one gate failing closed — and that single gate zeroed the
  whole PASS list again on the first post-deploy scan. The flag now covers it,
  and a lenient pass is **labelled** (`unverified_gates` per row, amber "Not
  verified" chip on the card, "Partial check" in the drawer) instead of being
  silently counted as a clean PASS.
- **`source_health.critical_source_failed`** now means "a gate blocked the
  entire universe". A degraded-but-passing run reports `degraded_gates` without
  escalating to an incident, so the dashboard does not cry outage when picks
  are being published.
- **The CA probe reports its real failure cause** (HTTP status + body preview +
  the exact query) instead of an opaque "not reachable" — the previous message
  was undiagnosable from a CI log.
- **`pyyaml`** was missing from `requirements-dev.txt`, so the backend CI job
  failed the first time `check_workflow_scripts.py` started checking the new
  workflow-lint script. Caught by CI on its first real run, fixed, and pinned
  by a test.

### Fixed — data integrity

- **Corporate actions**: correct endpoint parameters, a `DD-Mon-YYYY` parser
  (plus ISO fallbacks), IST-based "today", excluded action types widened to
  buybacks/capital reduction/scheme of arrangement, undateable excluded actions
  now fail closed, and failures are no longer cached for 12 h.
- **Surveillance**: replaced four invented endpoints (all 404) with the real NSE
  `reportASM` list plus the `sec_list.csv` master (trade-for-trade series and
  GSM remarks). `flag_only` now **fails closed**; it used to pass, which meant
  the gate had never excluded anything. Failed fetches are cached for 30 min,
  not 7 days.
- **`source_health`** block in the scan payload: per-gate source rollup with
  `critical_source_failed`. The scanner exits 3 (warning) instead of silently
  publishing a zero-PASS list, and the dashboard renders a "Source outage, not
  a quiet market" banner.
- **52-week drawdown**: measured on intraday highs over a **full 252-session
  window** (was closes with `min_periods=100`), fetched over 2y so the window can
  be complete; partial-window names fail closed with an explicit reason.
- **Entry state**: the plan anchors `entry_zone_high` to the scan close, so
  evaluating a fresh row always returned "in zone" and every card said "consider
  entering now". Chips now evaluate the **prior** snapshot's levels against
  today's price, and label the plan-only fallback.
- **Outcome tracker**: `--scan-phase` (`pre_open` snaps T+0 to the prior
  session) and **one cohort per trading date** — both daily runs land after the
  same close, so counting am+pm doubled N.
- **`approx_5y_avg_pe`** now actually runs for gate-passed names only (it was
  running for all 501 rows, contradicting its own comment).
- **`make_status(extra={...})`** flattened its dict instead of nesting it under a
  literal `"extra"` key.

### Fixed — operations

- **`ci.yml`** repaired and restructured: a dedicated `lint-workflows` job runs
  `check_workflows_parse.py`, which validates every workflow's YAML *and* its
  structure (jobs, steps, `uses`/`run`).
- **Smoke scan is offline**: `scripts/smoke_scan.py` drives the real pipeline
  with stubbed sources. The old test made 5 live yfinance calls, so one 429
  dropped coverage to 80% and CI failed for reasons unrelated to our code.
- **Healthchecks ordering**: the success ping is now the **last** step, so a
  failure in validation/commit/deploy is reported. A run cancelled while queued
  can only be caught by healthchecks' Period+Grace alert — documented.
- **Watchdog**: `GH_TOKEN` is now set for `gh run list` (it never was, so the
  duplicate-suppression check was dead and `run_state` was always `none`); an
  unknown state now suppresses instead of authorising; the window is 01–20 UTC
  so the evening slot is monitored.
- **Schedule attribution**: `github.event.schedule` is passed through, so a
  7.7-hour-late morning run reports 469 minutes of drift instead of being
  misattributed to the 10:30 window as "49 min late".
- **Deploy verification**: after deploying, the workflow asserts the site title
  and that the served `generated_at` matches the committed one.
- **Cache**: stable key + explicit `actions/cache/save` (keying on `run_id` meant
  the exact key never hit and every run wrote a fresh ~8 MB entry).
- **`git add`** split per path in the outcome tracker (a multi-path add stages
  nothing if any path is missing) and the digest's exit 2 is no longer a failure.

### Fixed — frontend

- **Zero-share trade crash**: `summarizeTrades` returned `{pnlAbs: 0, pnlPct:
  null}` and the journal header called `.toFixed` on the null — a white screen
  on every reload. Fixed, plus an `ErrorBoundary` and payload validation.
- **Header time**: date and time are now formatted in the same zone (they
  disagreed for every non-IST visitor).
- **Staleness**: grace comes from `scan_status.json` (`stale_after_minutes`,
  derived from measured drift) instead of a 30-minute guess that fired every
  trading day.
- **Performance payload** is loaded on demand (6.2 MB no longer blocks first
  paint); `/data/*` fetches revalidate instead of `no-store`.
- **Deploy size**: a Vite plugin prunes `dist/data/snapshots` to the newest 12
  (was 134 MB of history the app never requests).
- **Accessibility**: focus trap + focus restore in the drawer, keyboard-sortable
  table headers, the star button no longer swallows Space/Enter, visible focus
  rings restored, light-theme contrast fixed (2.43:1 → 5.1:1).
- **Seven sub-scores**: `conviction_holding` is rendered again (it was counted by
  "scored on N/7" but never drawn).
- CSV export serialises objects and escapes formula injection; 501 cards are
  memoised; `localStorage` reads cannot throw during render.

### Added

- `backend/scripts/check_workflows_parse.py`, `backend/scripts/write_scan_status.py`,
  `backend/scripts/smoke_scan.py`.
- `frontend/src/utils/scanData.js` + `usePriorPlans.js`, and 27 `node --test`
  frontend unit tests (`npm run test:unit`).
- Backend tests for the corporate-action date format, surveillance parsing,
  cohort dedupe, T+0 phase, source health, workflow guards, and the status writer
  (**280 total**).

### Known limitations (unchanged)

- GitHub `schedule` still drifts hours; use an external `repository_dispatch`
  trigger if intraday freshness matters. The workflow now accepts
  `repository_dispatch: scheduled-scan` for that.
- No score band has an established edge; the UI says so instead of asserting one.

## 1.6.0 — Shortlist-first dashboard

### Why

The dashboard was a 501-row data console: five KPI tiles, two banner
strips, all names shown by default, and a detail drawer with eight
sections. The scanner's own outcome tracker says only one cohort has a
measured edge — the pass_v3 **63+ score band** (mean excess vs Nifty
+3.76% at T+5, 60.4% hit rate, 95% CI +2.56%..+4.95%, n=96; the 55-60
band is *negative* at T+5). The signal was buried in the noise.

### Changed

- **Default view is now a Top Picks shortlist**: gate-passed names in the
  63+ band only. Each card leads with the trade plan (buy zone, stop, T1
  and upside), the entry state, and the two-to-four reasons the name
  cleared (confirmation, F-Score, conviction, RSI, 200EMA, capitulation).
- **KPI row cut from five tiles to three** (Top picks / Regime / Last
  scan). Universe, gate-pass count, and price coverage moved into the
  header subtitle.
- **Secondary surfaces collapsed**: "What changed since the last scan"
  (delta + recent-picks strips) and "Methodology & track record"
  (rationale + full performance tables) are now `<details>` panels,
  closed by default.
- **Filter tabs are picks-first**: `Top picks · N`, `All passes · N`,
  `Watchlist · N`, `Screened · N`. The card/table toggle is hidden on the
  picks tab (cards are the only sensible layout for a shortlist).
- **Regime caution** on the shortlist when the tape is risk-off, matching
  the tracker's negative risk-off cohort.

### Added

- `frontend/src/utils/picks.js` — pure shortlist logic mirroring
  `performance.py` pass_v3 bands and `regime_tag` thresholds.
- `frontend/src/components/TopPickCard.jsx` — the shortlist card.
- `frontend/src/utils/sizing.js` — shared position-sizing / risk math.

### Customer-centric decision layer

The card now answers the four questions a customer actually has, not just
"what is this stock":

- **What do I do now?** An action banner derived from price vs the plan
  (`entryAction`): "In the buy zone — consider entering now", "Above the
  buy zone — don't chase", "Stop breached — stand aside", etc.
- **Where do I buy and exit?** Buy zone, stop and target stay in one
  scannable grid.
- **What do I risk?** Per-share risk and reward in rupees and percent,
  measured at the **top of the buy zone** (the conservative fill). This
  replaces the misleading "R:R 1.5" headline: 1.5 only holds at the
  mid-zone fill, while the position sizer already assumes zone-top. The
  drawer labels the 1.5 as "mid-fill" and explains the difference.
- **How much do I buy?** A share-count preview from the customer's saved
  capital and risk-per-trade, using the same math as the drawer sizer
  (extracted to `sizing.js` so card and drawer can never disagree).

Also: the zero-picks empty state now tells the customer when the next
scan is due instead of leaving a dead end.

### Personal trade journal (local-only)

- **"I took this"** on a shortlist card logs the trade (fill, shares,
  stop, target) to `localStorage`. Nothing is uploaded; there is no auth,
  no account, and no server.
- A **"My trades"** panel shows each open position against the latest
  scan close: P&L %, rupee P&L, and R-multiple, plus a portfolio total.
  Entry and share count are editable inline; a trade can be removed when
  the customer is done with it.
- Status is descriptive ("Open", "Target reached", "Stop hit"), never a
  recommendation to exit. Unpriced symbols are counted, not hidden.
- New: `utils/trades.js` (pure status/aggregate math),
  `utils/useTradeJournal.js` (localStorage hook), `components/MyTrades.jsx`.
- **Non-goals:** broker integration, order placement, auto-exit
  detection, P&L history/charts, notifications, multi-device sync.

### Notes

- No JSON contract change; the backend is untouched. Everything renders
  from the existing `latest_scan.json` / `performance.json`.
- The 63+ threshold is not a new hard gate — it is the tracker's top
  band. If the band loses its edge in future cohorts, the shortlist
  should be redefined, not defended.

## 1.5.1 — Remove analytics (owner decision)

### Removed

- Fathom analytics integration (loader, event wiring, CSP origin,
  `VITE_FATHOM_SITE_ID` plumbing) — skipped by owner decision before it
  was ever activated. No data was ever collected; the CSP is back to
  `script-src 'self'`.
- `docs/analytics.md` retained as the north-star metric definition
  (weekly engaged sessions) plus a decision log, so re-adding a
  privacy-first provider later is a documented, single-commit path.

## 1.5.0 — Continuous feedback loop (report-only)

### Why

The outcome tracker measures what happened to every suggestion, but nothing
flowed back into the scoring weights — tuning was vibes. This closes the
loop: attribution data now produces direct evidence about which score
components predict outcomes, and shadows candidate weight sets against the
baseline on the same labelled rows.

### Added

- **`backend/scripts/evaluate_feedback.py`** (weekly workflow, stdlib-only,
  deterministic seed): sub-score rank ICs per window with bootstrap CIs,
  regime-split ICs, confirmation A/B cohorts, and **shadow re-scoring** —
  every closed row re-scored from its stored `sub_scores` under candidate
  weight sets (same renormalised blend as `scanner.py`), re-bucketed with
  pass_v3 bands, compared vs baseline.
- **`sub_scores` + `score_version` in `per_name` rows** (performance.py) —
  the labelled data the ICs need; older rows carry nulls and are skipped,
  so IC cohorts fill in as new snapshots land.
- **`SCORE_VERSION` stamp** (settings.py, emitted per row by
  scanner.to_json_records): every score now carries the identity of the
  weight regime that produced it, so a weight change is attributable in
  tracker data. Promotion protocol: bump it in the same commit as WEIGHTS.
- **`docs/feedback/feedback-report.md` + `feedback-latest.json`** —
  committed weekly by outcome-tracker.yml alongside performance.json.
- **Promotion checklist** embedded in every report: out-of-sample
  confirmation (4 consecutive weekly runs), CI comparison, no unexplained
  hit-rate regression, single-purpose commit. REPORT-ONLY by design — no
  auto-optimizer; a single-regime sample would make auto-fitting a
  overfitting machine.

### Notes

- First report's sub-score ICs are n=0: snapshots predating 1.5.0 store no
  `sub_scores` in per_name. Cohorts accrue automatically from the next
  scan onward. The confirmation A/B already has signal (n=148/916).

## 1.4.3 — Privacy-first analytics + public weekly digest + mobile fixes

### Added

- **Fathom analytics** (`frontend/src/utils/analytics.js`): cookieless,
  fail-silent, no-op unless `VITE_FATHOM_SITE_ID` is set at build time.
  Four fixed-name events (`drawer_open`, `per_symbol_lookup`,
  `csv_export`, `digest_open`); CSP scoped to the single analytics
  origin in netlify.toml. `docs/analytics.md` is the contract: north-star
  metric = weekly engaged sessions (visitors who open a drawer), plus the
  event map and what we deliberately refuse to measure.
- **Public weekly digest** (`backend/scripts/generate_digest.py` →
  `frontend/public/digests/YYYY-Www.md`): deterministic markdown scoreboard
  of the tracker's measured accuracy, committed weekly by
  outcome-tracker.yml, linked from the performance section (`digest_open`
  tracked). First digest: `2026-W36.md`.
- **Mobile fixes (≤600px)**: receipts banner stacks; pick chips wrap.

### Notes

- Unconfigured builds make zero analytics requests (local dev and forks
  are untracked by construction).

## 1.4.2 — Trust surface: receipts banner + recent-picks scorecard

### Why

The strongest product asset — the outcome tracker's published hit rates —
sat below the fold, and a user had to cross-reference two snapshots	hemselves to answer "what happened to the last batch of picks?". The
dashboard led with today's suggestions but never showed its own scoreboard
next to them.

### Added

- **Receipts banner** (`ReceiptsBanner` in `RecentPicksStrip.jsx`): one line
  above the filter bar, rendered from `performance.json` at runtime (never
  hardcoded): "Suggestions with a score of 63+ have beaten the Nifty 50 by
  +3.8% on average within 5 sessions (95% CI +2.6 to +5.0, n=96)" with a
  link to the forward-return section. Self-cancelling by construction —
  the banner renders ONLY when the top band's T+5 CI is entirely above
  zero and n >= 20, so a regime change that erases the edge silently
  removes the claim. Anchors to `#perf-heading`.
- **Recent-picks scorecard** (`RecentPicksStrip` + `utils/recentPicks.js`):
  "Last scan's picks, tracked" strip next to the delta strip. Joins the
  previous snapshot's gate-passed cohort against the latest scan's prices
  and classifies each pick with the existing `computeEntryState` engine —
  same labels, tones and ordering as the cards. Summary line ("26 in entry
  zone · 1 below zone · 1 at T1 · 12 extended"), up to 14 chips with
  per-symbol change %, and a fineprint noting it is a scoreboard, not
  advice. No pick is ever silently dropped: unpriced names show as
  "unpriced" (new muted entry-state tone).
- `frontend/src/utils/recentPicks.js` — pure join/classify helpers
  (mirrors `delta.js` pattern), including `resolveIndexEntry` extracted
  from DeltaStrip's inline heuristic for reuse.

### Notes

- The strip prefers the immediate prior snapshot (am-or-pm) rather than
  DeltaStrip's evening-to-evening rule: a morning cohort judged against
  tonight's prices is a legitimate receipts line, and the dismissal
  state is per-strip.
- The banner claims only what the tracker measured under one market
  regime (~6 weeks of data); the wording keeps "on average within 5
  sessions" scoped to the T+5 window rather than implying a general
  edge.

## 1.4.1 — Analytics UI: band-evidence chips + band x regime cross-tab

### Why

The 1.4.0 CIs established that the 63+ band has an edge and the 55-60 band
underperforms at T+5, but that evidence lived only in the dashboard's
performance section — the cards and drawer where suggestions are actually
consumed stayed silent. Separately, a single-regime sample cannot say
whether the 63+ edge is regime-dependent; the by_regime aggregates existed
but the band x regime cells did not.

### Added

- **Band-evidence chips** (`scanPlan.js: scoreBandChip`): cards and drawer
  now show "Top band 63+" (success tone) or "Weak band 55-60" (warning
  tone) with tooltips summarising the tracker evidence and its limits.
  Deliberately NOT a gate (1.3.0 rule: no new hard gates until existing
  ones are validated) — mid/low bands get no chip because no chip IS the
  honest signal for a coin flip.
- **Band x regime cross-tab** (`performance.py` -> `windows.T+*.by_regime_buckets`,
  `DetailDrawer.jsx`): per-(bucket, regime) cells with mean, CI and n,
  rendered at the bottom of the stock drawer. Cells with n < 5 render the
  count only. First regime-dependent read on whether the 63+ edge holds
  outside risk-on.
- `performance.json` regenerated offline so both features are live
  immediately.

### Validation

- 190 pytest passes (+1 cross-tab test); guards + frontend build green.

## 1.4.0 — Analytics: bootstrap CIs, pass_v3 buckets, per-symbol accuracy lookup

### Why

The forward-return attribution view answered "did the scanner's picks beat
Nifty?" but not "how sure are we?" — bare medians from small cohorts invite
over-reading. Separately, the fine-band review of per_name rows (69
snapshots, n=1454, 2026-09-06) showed the pass_v2 5-point bands were hiding
the top-end inflection: 60-64 behaved materially differently from 63+, while
55-59 was the worst cohort at every horizon.

### Added

- **Bootstrap 95% CI for cohort means** (`performance.py: bootstrap_ci`):
  percentile method, 500 resamples, deterministic via a fixed seed
  (BOOTSTRAP_SEED=20260906) so weekly tracker output stays reproducible and
  diffable. Reported as `ci95` on every cohort_stats cell; None below
  BOOTSTRAP_MIN_N=30 rather than a misleadingly precise interval. CI is for
  the MEAN (smooth bootstrap distribution), not the median.
- **Per-symbol accuracy lookup** (`PerSymbolAccuracy.jsx`): search any
  suggested symbol and see score-at-suggestion-time vs realized excess
  returns per snapshot and window. Grouped client-side from per_name rows;
  open/untrackable windows are shown as their reason, never dropped;
  per-symbol hit rate shown only at >= 3 trackable T+5 outcomes.
- Dashboard: new "Mean 95% CI" column in the bucket table; the fineprint
  explains that a CI spanning 0 means the bucket's edge is not established
  at this sample size.

### Changed

- **Score buckets pass_v2 -> pass_v3**: `63+` / `60-63` / `55-60` / `45-55`
  / `<45`. Finer cut at the top (where the edge concentrates), the weak
  band kept visible instead of merged away, mid-range left coarse where the
  fine-band signal is a coin flip. Cut points come from the fine-band
  review, not an optimisation pass. `score_bucket_pass_v2` is retained
  (boundary-frozen, unit-tested) for old-scheme views; regeneration
  re-buckets history losslessly from stored per-name scores.
- `performance.json` regenerated offline with pass_v3 + CIs so the new view
  is live immediately (T+5 trackable rose 1053 -> 1064: fresher prices
  resolved the 11 previously untrackable rows).

### What the CIs show (as of 2026-09-05 data)

- `63+` is the only bucket with a CI entirely above zero at every window
  (T+5 mean +3.76% [+2.56, +4.95]; T+10 +5.29% [+3.77, +6.85]; T+20
  +6.04% [+2.89, +9.16]).
- `55-60` is significantly BELOW the index at T+5 (mean -0.55%
  [-0.97, -0.16]) — the scanner's mid-upper band is actively worse than
  its low band at the short horizon.
- Mid/low buckets straddle zero at most windows — no established edge.

### Validation

- 189 pytest passes (+5: bucket scheme, legacy freeze, bootstrap CI);
- frontend build green.

## 1.3.3 — Ops: watchdog dedup, single CI pipeline, schedule source of truth

### Why

A project review (2026-09-06) found four operational issues:

1. **Watchdog over-triggering.** The watchdog fired `gh workflow run
   scan.yml` on EVERY 15-min tick while `latest_scan.json` was >45 min
   old. Because scan.yml's concurrency group queues rather than cancels,
   one drifted scan produced 1 scheduled run plus 3-4 queued watchdog
   duplicates — 10-12 scan commits/day vs the intended 2 (peaked at 12
   commits on 2026-08-24 and 20+ on 2026-08-26). Each duplicate re-hits
   yfinance/Screener from shared GHA egress, feeding the 429 problem.
2. **Dual CI pipelines.** `.circleci/config.yml` (a 500-line port of all
   four GHA workflows) was maintained alongside the live GHA workflows,
   even though its `triggers:` are inert on GitHub App projects — the
   cutover silently dropped every scheduled scan until the GHA crons were
   restored on 2026-08-31. Its cron guard validated the INERT CircleCI
   schedule, not the live one.
3. **Schedule defined in 2+ places.** The WINDOWS list lived inline in
   scan.yml's heredoc (and previously in the CircleCI heredoc too), with
   the cron expressions duplicated in the workflow YAML — drift between
   them silently misattributes `scheduled_window_utc`.
4. **Dead config.** `MIN_MARKET_CAP_CR` and `MAX_DE_RATIO` were defined in
   settings.py and documented as hard gates but imported nowhere — no
   market-cap or D/E gate has ever existed in scanner.py.

### Fixed

**Watchdog dedup (the load-bearing fix)**
- New `backend/scripts/watchdog_check.py`: pure, unit-tested decision
  logic. A scan is "late" only past `next_expected_utc` + 30 min grace
  (weekend/holiday aware — replaces the raw 45-min commit-age threshold
  that false-positived on every legitimately slow/delayed scan). The
  trigger fires ONLY when (a) no scan.yml run is queued or in-flight
  (`gh run list`, any run occupying the queue counts), (b) the watchdog's
  own 45-min cooldown has expired (marker file committed to
  `.github/.watchdog_last_trigger`, covering the queued-but-not-yet-
  visible gap `gh run list` misses), and (c) the scan is actually late.
- `watchdog.yml` rewritten: checkout + Python, `gh run list` state
  derivation, decision step (exit 2 = trigger), marker commit, then
  `gh workflow run`. healthchecks ping now carries `run_state` context.

**Single CI pipeline**
- `.circleci/config.yml` deleted. GHA is the pipeline. Do NOT re-add
  CircleCI UI schedule triggers (double-scan).
- `check_cron_consistency.py` repointed at the LIVE schedule: scan.yml's
  crons vs `SCAN_WINDOWS_UTC` in settings.py, plus a watchdog-cron sanity
  check.

**Single source of truth for the schedule**
- New `backend/scan_schedule.py`: `SCAN_WINDOWS_UTC` (in settings.py) +
  window attribution, next-expected-window, and cron-string math, shared
  by scan.yml's scan_status heredoc (now imports it instead of inlining),
  watchdog_check.py, and the CI guard. Covered by `test_scan_schedule.py`
  including a test that fails if scan.yml's crons drift from settings.

**Dead config removed**
- `MIN_MARKET_CAP_CR` / `MAX_DE_RATIO` removed from settings.py and the
  AGENTS.md gates table; scanner.py's module docstring now lists the
  actual 7 gates. Re-add the constant AND the gate together if the spec
  is ever revisited (1.3.0 rule: no new hard gates until existing ones
  are validated).

**Hygiene**
- `earnings.py`: replaced deprecated `datetime.utcnow()` (removes the
  pytest DeprecationWarning).

### Validation

- 184 pytest passes (was 157): +11 scan_schedule, +16 watchdog_check.
- Both CI guards green; frontend build green (208 KB JS / 30 KB CSS).

## 1.3.2 — Scan coverage: purge poisoned 429 cache + serial recovery

### Why

Post-1.3.1 GHA scan still reported **233/500 priced (46.6%)** and exited 2.
Wall-clock was ~88s at 5.7 stocks/s — retries never fired because
`actions/cache` restored **pre-1.3.1 rate-limit error payloads** as warm
hits. `should_cache` only blocked *writes*; poisoned *reads* still short-
circuited live fetches.

### Fixed

- `cached_call`: apply `should_cache` on **read**; delete failing entries
  and treat as miss (evicts historical 429 poison from GHA cache).
- `technicals`: retry empty history (soft throttle); tag empty-after-retry
  as rate-limited for coverage accounting.
- `run_scan`: serial **recovery pass** for rate-limited symbols (longer
  sleep, pause every 25 names).
- GHA: workers=4, sleep=0.5, timeout 60m.

### Validation

- pytest green (incl. poison-cache-on-read + recovery unit tests).

## 1.3.1 — Integrity: outcome tracker, coverage gate, score buckets

### Why

The published track record is the moat — but `performance.json` had
**146/146** `per_name` rows `untrackable: missing_stock_price` (empty
yfinance cache poison + fragile calendar math), and the latest scan left
**~52% of the universe unpriced** under yfinance 429s. Measurement was
theater. This release makes outcomes and coverage fail loudly and
honestly.

### Fixed

**Outcome tracker (`performance.py`)**
- Never cache empty price series (anti-poison).
- Batch yfinance download + retry; MultiIndex `Close` flatten.
- T+N via Nifty session calendar (not calendar-day approximation).
- `window_not_closed` separated from untrackable (expected for recent
  snapshots; excluded from quality alarms).
- `meta.trackable_count` / `untrackable_count` / `window_not_closed_count`
  + per-window `reasons` breakdown.
- `compute_performance.py` exits 1 when T+5 is all-untrackable despite
  closed windows (prevents silent empty commits).

**Scan coverage**
- Shared `yf_retry.call_with_retry` on technicals / F-Score / 5Y P/E.
- Rate-limit payloads are **not** written to the 12 h disk cache.
- Root JSON `coverage: {priced, universe, rate_limited, pct}`.
- scanner exits 2 when `coverage.pct < 0.85` so half-blind PASS lists
  never replace last-good `latest_scan.json`.
- GHA defaults: `--workers 6 --sleep 0.35`, timeout 45 min.

### Changed

- Score buckets → `pass_v2`: `60+` / `55-59` / `50-54` / `<50` (aligned
  to live PASS mass; aspirational 70/80 bands stayed empty).
- `cohort_stats` includes `hit_rate` (excess > 0); UI shows hit rate
  only when N ≥ 20.
- Dashboard: Priced KPI + low-coverage banner; PerformanceSection empty
  state explains reasons; Telegram digest coverage line.

### Validation

- 153 pytest passes; workflow script smoke + cron guard green.
- Frontend build green (45 modules).

## 1.3.0 — Accuracy plumbing: confirmation overlay, exit warnings, regime tagging

### Why

The tool ranks but doesn't yet *predict* — score weights are hand-tuned
and unvalidated. Before accuracy can be improved it must be *measured*,
and measurement needs labelled data. This release ships the plumbing
that snapshots must start carrying **today** so that in 3-6 months the
calibration, regime-conditional, and confirmation A/B analyses have
raw material to fit against. Every day without these fields is a lost
observation.

### Added

**Confirmation overlay (A/B label, not a gate)**
- `backend/technicals.py`: computes `confirmation_state` ∈ {confirmed,
  anticipatory} from RSI 3-session delta + last-close uptick. Raw
  features (`rsi_delta_3d`, `close_up_1d`, `vol_ratio_3v20`) also
  persisted so cohort analysis can re-cut later without re-fetching.
- New JSON fields per row: `confirmation_state`, `rsi_delta_3d`,
  `close_up_1d`, `vol_ratio_3v20`.
- Frontend chip on cards / table rows / drawer hero.

**Exit-side expectancy warnings (no prediction needed)**
- `backend/technicals.py`: `swing_high_63d` (3-month rolling high) and
  `atr_expansion_ratio` (ATR now vs 20 sessions ago).
- New JSON fields: `swing_high_63d`, `atr_expansion_ratio`.
- Drawer warnings section: flags when `entry_high < swing_high_63d <
  target_1` (T1 capped by nearby resistance) or `atr_expansion_ratio >
  1.3` (stop too tight).

**Regime tagging + per-name outcome rows (calibration raw material)**
- `backend/performance.py`: each per-name outcome row now carries
  `regime` (risk_on / neutral / risk_off from the snapshot's
  market_index_pct_from_ema200), `confirmation` state, score, and
  bucket. New `by_regime` aggregate section in `performance.json`.
- `frontend/src/components/PerformanceSection.jsx`: regime-split
  hit-rate table with honest "insufficient data" cells when N < 5.

### Changed

- `backend/technicals.py`: cache key bumped `v2 → v3` so the new fields
  land on the next scan instead of being masked by 12h cache (same
  lesson as the 1.2.1 earnings fix).

### Validation

- 131 pytest passes (was 126); new tests for regime thresholds,
  per_name row structure, by_regime splits, confirmation field
  pass-through, and exit-warning feature shape.
- Frontend build green (45 modules, 206 KB JS / 30 KB CSS).
- Fresh-cache production simulation: all three live tickers
  (RELIANCE, INFY, ATUL) produce internally consistent swing_high_63d
  ratios (1.11-1.16× current price).

### Deferred (3-6 months out, by design)

- **Calibration layer** (score → P(excess > 0 | bucket, regime)):
  needs accumulated per_name rows. The plumbing ships now.
- **Confirmation A/B verdict**: split PASS cohorts by
  confirmation_state once N is sufficient; keep or kill the overlay
  based on evidence.
- **Exit-warning A/B**: do T1-capped / ATR-expanding names
  underperform? Promote to score penalties if so.

### Hard exclusions (accuracy traps)

- No ML / XGBoost — guaranteed overfit at this N.
- No auto-tuning of score weights on in-sample cohorts.
- No new hard gates until existing ones are validated.
- No intraday data.

## 1.2.1 — Earnings extractor: handle dict-shaped yfinance calendar

### Fixed

- `backend/earnings.py`: yfinance >= 0.2.40 returns `Ticker.calendar` as a
  **dict** (`{'Earnings Date': [date, ...]}`), not a DataFrame. The 1.2.0
  extractor called `cal.empty`, silently fell through to
  `get_earnings_dates`, and produced `earnings_source_status='missing'`
  for every passed name on the first production run. The extractor now
  handles both shapes plus a `_to_date` normaliser (datetime.date /
  datetime / Timestamp / ISO-string). Verified live: ATUL, SAIL,
  HINDZINC, JINDALSTEL all surfaced "earnings in 6d" on the fix run.
- Cache key bumped `earnings:SYM` → `earnings:v2:SYM` to evict the 12 h
  "missing" entries written by the broken extractor (the restored
  actions/cache would otherwise have suppressed fresh fetches for 12 h).

### Validation

- 126 pytest passes (3 new regression tests: dict shape, past-only
  calendar, `calendar=None` fallback).
- Post-fix production scan: 10/24 passed names carry real earnings dates;
  14 remain `missing` (no yfinance data — fail-open by design).

## 1.2.0 — Decision-support layer, scan history, outcome tracking, Telegram digest

### Why

The scanner answered "what passed today?" but not the questions a trader
actually acts on: is this name in its entry zone *now*, what did the
watchlist do since the last scan, how many shares do I buy, and — the one
that justifies the whole system — do past PASS lists make money? This
release closes those gaps without changing any gate or score logic: the
git-committed JSON contract becomes a free append-only database, and the
frontend gets a decision layer on top of it.

### Added

**Scan history (B1)**
- `backend/scripts/snapshot_writer.py`: persists every scan as a dated,
  minified snapshot `data/snapshots/YYYY-MM-DD-{am|pm}.json` (~770 KB for
  Nifty 500 vs ~1 MB pretty-printed) plus `history_index.json`. Rolling
  90-day prune runs in the same step. New `scan.yml` step wires it in;
  the commit step now also adds `frontend/public/data/snapshots/`.

**Outcome tracking (C1) + hit-rate view (C2)**
- `backend/performance.py` + `backend/scripts/compute_performance.py`:
  weekly forward-return attribution (T+5/T+10/T+20) of the gate-passed
  cohort vs ^NSEI, per-snapshot cohorts (never pooled — overlapping
  windows are autocorrelated), median + IQR + N per bucket, untrackable
  symbols counted separately, never silently dropped.
- `.github/workflows/outcome-tracker.yml`: Saturday 04:00 UTC cron that
  writes `frontend/public/data/performance.json` and commits it.
- `frontend/src/components/PerformanceSection.jsx`: per-window ×
  score-bucket hit-rate table, hidden gracefully until data exists.

**"Since last scan" delta strip (B2)**
- `frontend/src/utils/delta.js` + `DeltaStrip.jsx`: fetches
  `history_index.json`, diffs against the previous **evening** snapshot
  (morning scans repeat prior close and would produce empty deltas),
  and surfaces new PASSes, dropped names, and watchlist entry-state
  triggers as a dismissible banner.

**Earnings proximity warning (B3)**
- `backend/earnings.py`: yfinance earnings-date lookup for gate-passed
  names only (bounded calls), 12 h cache, fail-open envelope. New JSON
  fields `earnings_date`, `earnings_within_days`,
  `earnings_source_status`. Frontend renders an "Earnings in Nd" chip
  (amber → red within 3 days) on cards, table rows, and the drawer.
  Warning only — never a gate; yfinance NSE earnings dates are
  frequently missing.

**Structured gate results (B4)**
- `gate_results: [{gate, passed, reason}]` in the JSON contract alongside
  the legacy `gate_fail_reason` string (kept for CSV compat). The drawer
  now renders a per-gate ✓/✗ checklist with inline values (F-Score,
  ADV, holdings %, drawdown, RSI, surveillance, corp actions).

**Telegram digest (C3)**
- `backend/scripts/send_digest.py` + new `scan.yml` step: regime, PASS
  count, top-5 by score, source warnings. Secrets-gated, soft-fails
  (`continue-on-error` + exit 0) — an alert outage never blocks a scan.
  Sends even on zero-PASS days (silence is ambiguous with failure).

**Frontend decision layer**
- Entry-state chip everywhere (in zone / extended +x% / below zone /
  stopped / at T1 / at T2), always labelled "as of scan close".
- Watchlist (localStorage) with stars on cards/rows/drawer, a Watchlist
  filter segment, and pin-to-top within the Passed view.
- Market-regime KPI (Nifty vs 200EMA) in the header.
- Position-size calculator in the drawer: sizes off entry-zone-high
  (worst-case 1.25·ATR stop distance), persisted capital/risk inputs.
- Score-honesty labels: "scored on N/7 components" (renormalisation
  disclosure), "Market adjustment ×0.85" line in SubscoreBars, and
  explicit "(fixed)" tags on R:R (R:R to T1 is a constant 1.5×ATR
  multiple, not a discriminating variable).
- Filter choice persisted across reloads.

### Changed

- `backend/scanner.py`: gate evaluation now also collects `gate_results`;
  earnings fetch wired in for gate-passed names. Docstring fix:
  `relative_strength_factor` returns {0.70, 0.85, 1.0, 1.05}, not
  [0.6, 1.1].

### Operator setup required (optional)

1. Create a Telegram bot via @BotFather; set repo secrets
   `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID`. Without them the digest
   step is a logged no-op.

### Validation

- 123 pytest passes (was 96), incl. new suites: snapshot_writer,
  performance (cohort stats, buckets, untrackable), send_digest,
  earnings, and extended JSON-contract tests for `gate_results` +
  earnings fields.
- Frontend build green (45 modules).
- End-to-end against the committed 2026-07-17 scan: snapshot writer +
  90-day prune, digest message build, performance payload build, and a
  NaN/`allow_nan=False` regression check on the new fields all pass.

## 1.1.9 — Drop Del. val column from UI

### Why

After the 1.1.8 Liquidity Adequacy gate shipped, the yfinance traded-value
proxy (`volume × close`) can no longer satisfy any hard gate and is never
the right answer to the buyer's "is this name liquid?" question. Showing
it as a "Del. val (₹cr)" column with a `proxy` badge just invited
"what does proxy mean?" confusion and visual noise on every row.

### Changed

- `frontend/src/App.jsx`, `DetailDrawer.jsx`: removed the **Del. val
  (₹cr)** column from the table, the CSV export, and the drawer's
  hard-gates block. The drawer now shows a single
  **Liquidity / ADV (₹cr)** row with a small `adv` / `delivery_actual`
  chip on whichever path satisfied the gate.
- `frontend/src/components/Rationale.jsx`: dropped the DEL. VAL term
  entirely; rewrote the intro copy to make clear that the bhavcopy
  delivery signal is optional (only ever tightens the gate, never
  inflates it).
- `frontend/src/styles.css`: removed the unused `.proxy-badge` rule.

### Removed (visual only)

- `proxy-badge` HTML — no remaining consumers. The internal `delivery_*`
  JSON fields stay for traceability.

## 1.1.8 — Liquidity Adequacy gate (proxy delivery demoted)

### Why

The "delivery ≥ ₹5cr" hard gate was being satisfied by the yfinance
single-day traded-value proxy (volume × close) whenever NSE bhavcopy was
unreachable. Traded value is typically 2-3× real delivery, so the
PASS list was inflated and the dashboard's strongest signal was no
longer trustworthy.

### Changed

- `backend/scanner.py`: replaced `gate_delivery_value` with
  `gate_liquidity_adequacy`. A row now PASSes if EITHER real NSE/BSE
  delivery ≥ ₹5cr is available, OR its 20-session average traded value
  (ADV) from yfinance is ≥ ₹10cr. Single-day traded-value proxy is no
  longer a valid gate path on its own.
- `backend/technicals.py`: computes a true 20d ADV (mean of
  `volume * close` over the last 20 valid sessions, min_periods=15) and
  exposes `adv_value_inr` + `adv_sessions`.
- `backend/settings.py`: adds `MIN_ADV_VALUE_INR`, `ADV_LOOKBACK_SESSIONS`,
  `ADV_MIN_SESSIONS`. Existing `MIN_DELIVERY_VALUE_INR` is retained for
  the real-delivery path.
- JSON contract: new fields `adv_value_inr`, `adv_sessions`,
  `liquidity_gate_path` — values are `"delivery_actual"` when real NSE
  delivery satisfied the gate, `"adv"` when the 20d ADV fallback did,
  or `null` when the gate failed. Surfaces which path satisfied the
  gate so the UI can label it.
- `backend/settings.py`: also adds `MIN_ADV_SECONDARY_FLOOR_INR` (₹3cr)
  as a secondary ADV floor when the real-delivery path passes (prevents
  thinly-traded names from sneaking through on a single high-delivery
  day) and `ADV_HARD_CEILING_INR` (₹5000cr) to clamp yfinance volume
  outliers from suspension/resumption sessions.

### UI

- Table gains an **ADV (₹cr)** column ahead of the delivery column.
- The delivery column shows `—` for proxy rows; proxy is now annotated
  as "not used by the gate" in the drawer.
- Detail drawer shows both ADV and (when available) real delivery, with
  a small `gate` chip on whichever one satisfied the liquidity gate.

### Validation

- 93 pytest passes; frontend build green.
- No PASS row with `delivery_kind == "traded_value_proxy"` unless
  `adv_value_inr >= MIN_ADV_VALUE_INR`.

## 1.1.7 — Watchdog window extended + cancellation alert

### Changed

- `.github/workflows/watchdog.yml`: cron window extended from
  `*/15 1-11` to `*/15 1-13` UTC (06:30–19:00 IST, was 06:30–17:00 IST).
  Gives the watchdog an automated recovery path for the 16:00 IST
  evening slot when the 10:30 UTC cron gets cancelled during the GH
  Actions free-tier runner peak (11:30–13:30 UTC).

### Added

- `.github/workflows/scan.yml`: new `if: cancelled() && event == schedule`
  step that pings a dedicated `HEALTHCHECK_PING_URL_CANCELLED` healthchecks
  URL with `/fail` when a scheduled run is cancelled. Operator gets an
  early alert (email/Slack) before the next watchdog tick, so manual
  re-trigger via `gh workflow run scan.yml` or the `trigger-scan.js`
  function can land fresh data within minutes.

### Why

On 2026-07-09 the 10:30 UTC scheduled scan and a follow-up `workflow_dispatch`
at 11:38 UTC both sat in the GH Actions queue for the full 15 min
without ever being assigned a runner, then were auto-cancelled. The
watchdog's previous 11:30 UTC window cutoff meant no automated recovery
was possible until the next morning's cron. Now the watchdog covers
the peak-failure window and the operator gets pinged the moment a
cancellation lands.

### Operator setup required

1. Create a third healthchecks.io check named
   "NSE Swing Scan — Cancelled" (period 1h, grace 30 min).
2. Set the resulting URL as the new GitHub repo secret
   `HEALTHCHECK_PING_URL_CANCELLED`. Absent → no-op with `::notice::`
   log (matches the existing healthchecks secret pattern).

## 1.1.6 — Cron drift monitoring: healthchecks.io pings + watchdog workflow

### Added

- `.github/workflows/scan.yml`: three new ping steps that hit a
  healthchecks.io URL at `/start`, `/fail`, and the success endpoint.
  Optional via `HEALTHCHECK_PING_URL_MORNING` and
  `HEALTHCHECK_PING_URL_EVENING` repo secrets; absent → no-op with
  `::notice::` log. The cron expression that triggered the run is read
  via `github.event.schedule` so the workflow picks the right URL
  based on morning vs evening slot.
- `.github/workflows/watchdog.yml`: redundant cron that runs every 15
  min during market hours (01:00–11:30 UTC). Checks `latest_scan.json`
  age on `main` and, if stale >45 min, fires `gh workflow run scan.yml`
  for self-recovery. Pings its own healthchecks.io URL via
  `HEALTHCHECK_WATCHDOG_URL` with `?stale=` and `?age_min=` query
  params so alerts carry context.
- README § "Monitoring (healthchecks.io + watchdog)" with the full
  one-time setup procedure.

### Why

GitHub Actions scheduled cron is best-effort. The 16:00 IST (10:30 UTC)
cron on 2026-07-03 did not fire at all. Recent prior crons drifted
1h54m–3h18m late. healthchecks.io detects missed/failed runs via
absent or `/fail` pings; the watchdog provides a redundant backstop
that can also auto-trigger a recovery scan.

### Operator setup required

1. Sign up at <https://healthchecks.io> (free).
2. Create two checks for the scan slots (period 12h, grace 4h).
3. Create one check for the watchdog (period 1h, grace 1h).
4. Set three GitHub Actions secrets: `HEALTHCHECK_PING_URL_MORNING`,
   `HEALTHCHECK_PING_URL_EVENING`, and `HEALTHCHECK_WATCHDOG_URL`.
   (See README for details.)

## 1.1.5 — Multi-provider delivery data with yfinance traded-value proxy

### Changed

- `backend/bhavcopy.py`: replaced single-source NSE fetch with a
  three-provider fallback chain. When NSE bhavcopy is blocked by Akamai
  (the persistent state since mid-2026), the scanner now reports
  real-looking data from yfinance's daily OHLCV (`volume × close`) as a
  traded-value proxy, and BSE archives as a last resort.

### Added

- `delivery_kind` field on each stock's record. Values:
  - `"actual"` — real delivery data from NSE or BSE bhavcopy
  - `"traded_value_proxy"` — fallback proxy from yfinance (volume × close;
    typically 2-3× real delivery value because it includes intraday trades)
- `delivery_fallback_from` field naming the original source the proxy
  replaced (e.g. `"nse:bhavcopy"`).
- Frontend proxy badge: rows with `delivery_kind == "traded_value_proxy"`
  display a yellow `proxy` chip next to the value, with a tooltip
  explaining the source. The label switches from "Delivery (₹cr)" to
  "Traded val (₹cr)" so the column header is honest about the data.
- `provider_chain` list in the bhavcopy source_status payload, recording
  which providers were tried and their outcomes.

### Trade-off

The ₹5 cr delivery gate uses the proxy value when NSE is unreachable,
which is approximately 2-3× the real delivery threshold. So rows that
fail the real NSE gate would have passed the proxy gate. The badge in
the UI makes this visible. When NSE returns, the gate tightens back to
real delivery data automatically.

## 1.1.4 — Bump GitHub Actions to drop Node 20 deprecation warning

### Changed

- `actions/checkout` v4 → v7
- `actions/cache` v4 → v6
- `actions/setup-python` v5 → v6
- `actions/setup-node` v4 → v6

GitHub is deprecating Node 20 on hosted runners; the v4/v5 action pins
were being forced onto Node 24 and emitting a deprecation warning on
every workflow run. The bumped versions target Node 24 natively.

## 1.1.3 — Expand universe to Nifty 500 with ~5–7 min cold-cache runtime

### Changed

- Workflow `--top-n 200` → `--top-n 500`: full Nifty 500 universe, up from
  top 200. Coverage now includes mid/small-cap names that actually drive
  swing-trade volume.
- Drift calculation in the "Write scan_status.json" step now picks the
  scheduled window whose HH:MM is closest to `now`'s wall-clock (circular
  minute-distance). Replaces the previous `max(past)` heuristic which
  misattributed multi-hour-delayed crons to the wrong slot.

### Added

- yfinance result caching: `compute_technicals`, `compute_fscore`,
  `approx_5y_avg_pe`, and `compute_nifty50_context` now read/write
  on-disk JSON caches keyed on ticker symbol with 12 h TTL (24 h for
  fundamentals). Warm-cache scans complete in ~30-90 s instead of 3-5 min.
  Tests bypass the cache via the `NSE_SWING_NO_CACHE=1` env var (set
  automatically in `backend/tests/conftest.py`).
- `UNIVERSE_DEFAULT_TOP_N = 500` in `backend/settings.py`.
- `YF_CACHE_TTL_SECONDS` (12 h) and `YF_FUNDAMENTAL_CACHE_TTL_SECONDS`
  (24 h) in `backend/settings.py`.
- Frontend drift pill now surfaces `scheduled_window_utc` so the user can
  see which scheduled slot the run was attributed to
  (e.g. `12 min ago • 17 min late (03:30 UTC)`).
- `Write scan_status.json` and `Commit and push updated scan` workflow
  steps now both gate on `if: success()`, preventing `scan_status.json`
  from lagging `latest_scan.json` if the Write step fails.
- Regression tests in `backend/tests/test_cache.py` that exercise the
  cache wrapper paths with `NSE_SWING_NO_CACHE` unset, catching the
  NameError-on-missing-import class of bug.

### Performance (projected, not yet measured)

- Cold-cache Nifty 500 scan with `workers=12, sleep=0.2`: **~5-7 min**
  (vs ~12-20 min projected for 500 stocks with the old 200-stock
  config). The yfinance cache is the main speedup — per-stock cost drops
  from ~6 s (cold) to ~0.4 s (warm).
- Warm-cache scan (same day, second run): **~30-90 s** (vs ~5-10 min).

### Fixed

- `backend/fscore.py`: `approx_5y_avg_pe` now imports
  `YF_CACHE_TTL_SECONDS` (was missing, caused `NameError` at runtime
  in production; masked by `NSE_SWING_NO_CACHE=1` in tests).

### Known limitations

- 12 h TTL on price-derived fields (current_price, 52W high, ATR, ADTV)
  is unsafe across stock splits / demergers. The cached scalars will
  reflect the pre-split snapshot for up to 12 h after a corporate action.
  Documented; revisit if NSE-listed splits become more frequent.
- `--workers 16 / --sleep 0.1` was tried and reverted to the safer
  `12 / 0.2` config after empirical rate-limit concerns (Screener.in
  HTML scrape + yfinance burst on a shared GH Actions egress IP).
- Multi-hour cron delays can still misattribute the scheduled window in
  `scan_status.json` (GitHub Actions does not expose which cron
  expression fired). The closest-clock-time heuristic handles small/medium
  drift; very-large drifts (rare) may surface a misleading window.

## 1.1.2 — Live freshness indicator + tighter edge cache

### Added

- `frontend/public/data/scan_status.json`, committed alongside
  `latest_scan.json` by `.github/workflows/scan.yml`. Contains
  `generated_at`, `triggered_at`, `commit_sha`, `run_id`, `trigger`
  (`schedule` | `workflow_dispatch`), `scheduled_window_utc`,
  `scheduled_cron`, and `drift_minutes` (for scheduled runs).
- "Last scan" KPI on the dashboard now shows relative age
  (e.g. `12 min ago`) and a drift indicator
  (e.g. `• 17 min late vs schedule`). Accent colour: green < 14 h,
  amber 14–20 h, red > 20 h. Falls back gracefully when
  `scan_status.json` is unavailable.
- Stale-data banner now links to the GitHub Actions tab.

### Changed

- `netlify.toml`: `/data/*` cache-control tightened from
  `public, max-age=300, stale-while-revalidate=600` to
  `public, max-age=60, must-revalidate`. Perceived staleness drops
  from ~15 min to ~60 s after a successful scan push.

## 1.1.1 — Expand universe to Nifty 200

### Changed

- Default universe bumped from Nifty 100 to **Nifty 200** (top 200 by
  free-float market cap). The top 200 covers large- and mid-cap names that
  actually see swing-trade volume, with ~5-8 min cold / ~2-4 min warm
  runtime at 12 workers.
- Workflow bumped to `--top-n 200 --workers 12` to compensate for the
  larger universe.

## 1.1.0 — Top-N universe + parallel scan

### Changed

- Default universe is now the **Nifty 100** (top 100 by free-float market cap) instead of the full Nifty 500.
  The top 100 covers the names that swing traders actually watch and gives the
  best signal-to-noise. Use `--top-n 500` for the full list when needed.
- Scanner is now **multi-threaded** via `ThreadPoolExecutor` (default 8 workers).
  yfinance releases the GIL during HTTP I/O, so this is effective without
  switching to multiprocessing. Typical Nifty 100 cold-cache runtime: ~1-3
  minutes (was ~30 minutes single-threaded on Nifty 500).
- Workflow now invokes `python scanner.py --top-n 100 --workers 8 --sleep 0.2`.

### Added

- New `fetch_universe(top_n)` and per-index fetchers `fetch_nifty100`,
  `fetch_nifty200`, `fetch_nifty500` in `universe.py`.
- New CLI flags `--top-n {100,200,500}` and `--workers N`.
- Per-stock work factored into `_evaluate_one_stock` for testability.
- Progress logging every 25 stocks with elapsed time, rate, and ETA.
- `KeyboardInterrupt` cleanly cancels the worker pool.
- 6 new tests for top-N selection and the parallel path.

## 1.0.0 — Public launch

Initial public release. Closes the free-data feature gaps documented in
earlier `backend/README.md`.

### Added

- True delivery value from NSE daily bhavcopy (`bhavcopy.py`).
- T-group / GSM / suspension hard gate with NSE → BSE fallback (`surveillance.py`).
- Promoter / FII / DII conviction hard gate via Screener.in (`holdings.py`).
- Pending corporate actions hard gate (NSE corporate actions).
- ATR(14)-based entry zone / stop-loss / targets (`technicals.py`).
- Relative-strength vs Nifty 50 soft factor (`scanner.py`).
- Source-status envelope (`source_status.py`) — every external fetch reports
  one of `ok`, `missing`, `source_failed`, `fallback_used`, `flag_only`,
  `not_applicable`. Hard gates fail-closed on `source_failed`.
- On-disk JSON cache with per-source TTLs (`cache.py`).
- pytest suite covering RSI/ATR math, named gate functions, bhavcopy parser,
  holdings parser, source-status envelope, and the JSON output contract.
- GitHub Actions CI workflow (`.github/workflows/ci.yml`) for backend
  pytest + smoke scan + frontend build.
- Scheduled-scan concurrency, dependency caching, and JSON contract
  validation step (`.github/workflows/scan.yml`).
- Netlify security headers (CSP, X-Frame-Options, Referrer-Policy) and a
  longer cache for `/data/*` (`netlify.toml`).
- Frontend: new columns (delivery, holdings, ATR, T1, Stop), source-status
  badges, CSV export, stale-data warning, keyboard accessibility,
  meta/OG/favicon metadata, a richer expanded detail panel.
- `LICENSE` (MIT), `SECURITY.md`, `CONTRIBUTING.md`, `docs/methodology.md`.

### Changed

- `scanner.py` gate logic refactored into named functions (one per criterion).
- Operator-precedence bug on the original `tech.get("error") or …` line fixed.
- ATR(14) replaces ad-hoc ATR for the entry/target/stop output.
- F-Score threshold made configurable (`settings.py`), default unchanged at
  `>=6`; spec `>7` is documented as stricter and tunable.
- Universe is fetched once; surveillance / bhavcopy / nifty50 / per-symbol
  holdings and corporate actions are fetched once and shared across the
  scan.
- README and `backend/README.md` rewritten to reflect the new gates and to
  move the unresolved items (earnings surprise, backtested weights) into
  an explicit Limitations section.

### Deferred (Phase 2)

- **Earnings surprise** — no negative surprise in last 2 quarters. Requires
  consensus-estimate data, which is not available from a clean free source
  for Indian mid-caps. Defer until a paid source or community-shared estimate
  feed is wired in.
- **Backtested weight calibration** — the soft-score weights and F-Score
  threshold are hand-tuned starting points, not optimized. A separate
  backtesting harness against historical NSE data is needed before treating
  the score as a strategy signal.
- **Real-time / intraday scanning** — out of scope; current cadence is
  twice daily at IST 09:00 and 16:00.
