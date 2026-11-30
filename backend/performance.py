"""
performance.py
Forward-return attribution for the gate-passed cohort of each historical
snapshot. Implements the C1 plan item.

Statistical rules (per the strategic review §6 — non-negotiable):
  - Report per-scan-date cohorts, not pooled per-name rows (avoid the
    apparent N-inflation from overlapping T+20 windows across consecutive
    scans).
  - Report N per cohort, median + IQR (not just mean — small samples
    and skewed distributions make means misleading).
  - Mark untrackable symbols (delisted / suspended / yfinance fetch
    failed) as a separate bucket; never silently drop them.
  - window_not_closed is NOT untrackable — it is expected for recent
    snapshots and excluded from quality alarms.
  - Compute excess return per-name vs ^NSEI over the same window — pooled
    stock returns without subtracting the index overstate hit rate in
    bull regimes and understate it in bear regimes.
  - Report a deterministic bootstrap 95% CI for the cohort mean (seeded;
    None below BOOTSTRAP_MIN_N) so interval width is visible — cohorts
    are small and skewed, and a bare median invites over-reading.

Cohorts: T+5, T+10, T+20 trading sessions from the snapshot date.
Trailing window: matches snapshot retention (90 days).

This module is import-safe (no yfinance dependency at import time) so
it can be tested without network access.
"""
from __future__ import annotations

import datetime
import json
import os
import random
import statistics
import time
from collections import Counter
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from settings import (
    RELATIVE_STRENGTH_HARD_PENALTY,
    RELATIVE_STRENGTH_MILD_PENALTY,
    WEIGHTS,
)

# Trading days to evaluate at. T+5/T+10/T+20 covers short and medium swing
# windows; widen cautiously — small-sample noise grows fast.
WINDOWS = [5, 10, 20]

# Bucket scheme history:
#   pass_v2 — 60+/55-59/50-54/<50. Fine bands showed 60-64 behaving
#             differently from 63+ while 55-59 was the worst cohort, so the
#             5-point bands hid the top-end inflection (1.4.0 review).
#   pass_v3 — 63+/60-63/55-60/45-55/<45, on the weights-2026-06-v1 score.
#   pass_v4 — CURRENT, on the weights-2026-11-v2 score: support_proximity
#             retired, the x1.05 bonus removed, and the relative-strength
#             adjustment changed from a multiplier to an additive penalty.
#
#             Those changes lifted and de-capped the distribution, so keeping
#             the old numbers would have reclassified ~38% of the universe as
#             "top" instead of the 18.4% the band was calibrated to select. The
#             cuts below are the OLD bands re-expressed on the new scale with
#             the same selection share, not new thresholds:
#
#                 old 63 -> 74   (18.4% selected)
#                 old 60 -> 70   (25.3%)
#                 old 55 -> 64   (39.8%)
#                 old 45 -> 53   (70.4%)
#
#             Measured on realised excess vs Nifty, the top band is unchanged
#             (T+5 -0.25% vs -0.26%, T+10 -0.84% vs -1.03%, T+20 -0.63% vs
#             -0.96%) — which is the point: this re-scores the same names, it
#             does not invent an edge.
# BUCKET_BANDS pairs each label with its INCLUSIVE lower bound, descending.
# Anything below the last lower bound falls into "<52". Keep BUCKET_ORDER
# (display order, consumed by meta.buckets and the empty bucket maps) in sync.
BUCKET_SCHEME = "pass_v4"
BUCKET_BANDS = [("74+", 74), ("70-74", 70), ("64-70", 64), ("53-64", 53)]
BUCKET_ORDER = [label for label, _ in BUCKET_BANDS] + ["<53", "unknown"]

# Deterministic bootstrap CI for cohort means.
# BOOTSTRAP_SEED pins the resampling RNG so identical input always yields
# identical intervals — the weekly tracker output stays diffable/reproducible.
# BOOTSTRAP_ITERS=500 keeps the 2.5/97.5 percentile endpoints stable enough
# for display without a visible runtime cost in the weekly CLI.
# BOOTSTRAP_MIN_N: below ~30 the percentile bootstrap for a mean is mostly
# noise (and wide open); report None instead of a misleadingly precise
#-looking interval.
BOOTSTRAP_SEED = 20260906
BOOTSTRAP_ITERS = 500
BOOTSTRAP_MIN_N = 30

# Reasons that mean "not yet measurable" rather than fetch failure.
WINDOW_NOT_CLOSED = "window_not_closed"


def _percentile(sorted_vals: List[float], p: float) -> Optional[float]:
    """Linear-interpolated percentile (no numpy). p in [0, 100]."""
    n = len(sorted_vals)
    if n == 0:
        return None
    if n == 1:
        return sorted_vals[0]
    k = (p / 100) * (n - 1)
    f = int(k)
    c = min(f + 1, n - 1)
    if f == c:
        return sorted_vals[f]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def cohort_stats(returns_pct: List[float]) -> dict:
    """
    Median + IQR + N + mean + hit_rate + bootstrap CI for one cohort.
    hit_rate = fraction with excess_return_pct > 0 (None when empty).
    ci95 = deterministic bootstrap 95% CI for the mean (None when n <
    BOOTSTRAP_MIN_N — see bootstrap_ci).
    """
    if not returns_pct:
        return {
            "n": 0,
            "median": None,
            "q1": None,
            "q3": None,
            "mean": None,
            "hit_rate": None,
            "ci95": None,
        }
    s = sorted(returns_pct)
    median = statistics.median(s)
    mean = statistics.fmean(s)
    q1 = _percentile(s, 25)
    q3 = _percentile(s, 75)
    hits = sum(1 for v in s if v > 0)
    return {
        "n": len(s),
        "median": round(median, 2),
        "q1": round(q1, 2) if q1 is not None else None,
        "q3": round(q3, 2) if q3 is not None else None,
        "mean": round(mean, 2),
        "hit_rate": round(hits / len(s), 3),
        "ci95": bootstrap_ci(s),
    }


def bootstrap_ci(sorted_vals: List[float]) -> Optional[dict]:
    """
    Deterministic bootstrap 95% CI for the cohort MEAN (percentile method).

    Mean, not median: with BOOTSTRAP_ITERS resamples the mean's bootstrap
    distribution is smooth, while a median CI from an ordered sample is
    dominated by the middle order statistics (granular and sticky).
    Fixed BOOTSTRAP_SEED means repeated weekly runs produce identical
    output for identical input. Returns None below BOOTSTRAP_MIN_N.
    """
    n = len(sorted_vals)
    if n < BOOTSTRAP_MIN_N:
        return None
    rng = random.Random(BOOTSTRAP_SEED)
    means: List[float] = []
    for _ in range(BOOTSTRAP_ITERS):
        counts = Counter(rng.choices(range(n), k=n))
        means.append(sum(v * counts.get(i, 0) for i, v in enumerate(sorted_vals)) / n)
    means.sort()
    return {
        "low": round(_percentile(means, 2.5), 2),
        "high": round(_percentile(means, 97.5), 2),
    }


def score_bucket_pass_v2(score: Optional[float]) -> str:
    """Legacy 1.3.x bucketing, kept for re-bucketing historical per_name rows."""
    if not isinstance(score, (int, float)):
        return "unknown"
    if score >= 60:
        return "60+"
    if score >= 55:
        return "55-59"
    if score >= 50:
        return "50-54"
    return "<50"


def score_bucket(score: Optional[float]) -> str:
    """pass_v3 buckets — see BUCKET_BANDS / BUCKET_ORDER above."""
    if not isinstance(score, (int, float)):
        return "unknown"
    for label, lower in BUCKET_BANDS:
        if score >= lower:
            return label
    return "<53"


# Regime tag thresholds — mirror the frontend regime chip (scanPlan.js).
# risk_on: Nifty > +2% above 200EMA; risk_off: < -2%; neutral: in between.
def regime_tag(idx_pct_from_ema200: Optional[float]) -> str:
    if not isinstance(idx_pct_from_ema200, (int, float)):
        return "unknown"
    if idx_pct_from_ema200 > 2:
        return "risk_on"
    if idx_pct_from_ema200 < -2:
        return "risk_off"
    return "neutral"


def _scan_regime(scan: dict) -> str:
    """Pick the regime tag for a whole snapshot from any row's
    market_index_pct_from_ema200 (universe-constant)."""
    for s in scan.get("stocks", []):
        v = s.get("market_index_pct_from_ema200")
        if isinstance(v, (int, float)):
            return regime_tag(v)
    return "unknown"


def _window_label(window: int) -> str:
    return f"T+{window}"


# NSE cash market opens at 09:15 IST = 03:45 UTC. A snapshot generated before
# that on a trading day is describing the PREVIOUS close.
MARKET_OPEN_UTC_HOUR, MARKET_OPEN_UTC_MINUTE = 3, 45


def infer_scan_phase(scan: dict) -> str:
    """
    "pre_open" or "post_close" for a snapshot, from its own timestamp.

    Why this is not a constant: the two daily runs are 03:30 UTC (pre-open) and
    10:30 UTC (post-close). While GitHub's cron drifted by hours both landed
    after the close, so `post_close` was universally right by accident. Now
    that the schedule is punctual, the morning snapshot genuinely precedes the
    open and its stored price is the *previous* close — so its T+0 must be the
    prior session or every cohort shifts by a day.

    An explicit `--scan-phase` still overrides this (see compute_performance).
    """
    generated_at = (scan.get("generated_at") or "").strip()
    if not generated_at:
        return "post_close"
    try:
        dt = datetime.datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    except ValueError:
        return "post_close"
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone.utc)
    dt = dt.astimezone(datetime.timezone.utc)
    # Weekend scans are re-runs of Friday's close; never "pre-open".
    if dt.weekday() >= 5:
        return "post_close"
    before_open = (dt.hour, dt.minute) < (MARKET_OPEN_UTC_HOUR, MARKET_OPEN_UTC_MINUTE)
    return "pre_open" if before_open else "post_close"


def snapshot_slot(label: str, scan: Optional[dict] = None) -> str:
    """'am' / 'pm' for a snapshot label like '2026-11-04-pm'."""
    tail = str(label).rsplit("-", 1)[-1]
    if tail in ("am", "pm"):
        return tail
    return "am"


def scan_date_of(scan: dict) -> Optional[datetime.date]:
    """Trading date a snapshot belongs to (UTC date of `generated_at`)."""
    generated_at = (scan.get("generated_at") or "")[:10]
    try:
        return datetime.date.fromisoformat(generated_at)
    except ValueError:
        return None


def dedupe_snapshots_by_date(
    snapshots: List[Tuple[str, dict]],
) -> List[Tuple[str, dict]]:
    """
    Keep one snapshot per trading date, preferring the later (pm) slot.

    Both daily scans currently land after the close, so the am and pm snapshots
    describe the same session. Treating them as two independent cohorts roughly
    doubles N and makes every confidence interval look tighter than the data
    supports — they are not two observations, they are the same one twice.
    Snapshots without a parseable date are passed through untouched.
    """
    by_date: Dict[datetime.date, Tuple[str, dict]] = {}
    passthrough: List[Tuple[str, dict]] = []
    out: List[Tuple[str, dict]] = []
    for label, scan in snapshots:
        d = scan_date_of(scan)
        if d is None:
            passthrough.append((label, scan))
            continue
        prior = by_date.get(d)
        if prior is None or snapshot_slot(label) == "pm":
            by_date[d] = (label, scan)
    out.extend(by_date[d] for d in sorted(by_date))
    out.extend(passthrough)
    out.sort(key=lambda item: (scan_date_of(item[1]) or datetime.date.min, snapshot_slot(item[0])))
    return out


def _empty_bucket_map() -> Dict[str, List[float]]:
    return {b: [] for b in BUCKET_ORDER}


def _is_additive_score_version(score_version: Optional[str]) -> bool:
    """True for SCORE_VERSION >= weights-2026-11-v2 (additive RS penalty)."""
    if not isinstance(score_version, str):
        return False
    return score_version >= "weights-2026-11-v2" and score_version.startswith("weights-")


def relative_strength_penalty_from_factor(
    market_correction_factor,
    *,
    base_score: Optional[float] = None,
    score_version: Optional[str] = None,
) -> float:
    """
    Recover the additive penalty from a stored `market_correction_factor`.

    Rows written before weights-2026-11-v2 stored the factor as a MULTIPLIER
    (0.70 / 0.85 / 1.00 / 1.05). Rows written in weights-2026-11-v2+ store it
    as the equivalent multiplier `1 - penalty/base`, where `1 - 15/base > 0.70`
    whenever `base > 50`! When `score_version` is additive-era and `base_score`
    is known, recover `implied = base_score * (1 - factor)` and snap to the
    nearest valid penalty {0, MILD, HARD}.
    """
    if not isinstance(market_correction_factor, (int, float)):
        return 0.0
    factor = float(market_correction_factor)
    if factor >= 1.0:
        return 0.0
    if _is_additive_score_version(score_version) and isinstance(base_score, (int, float)) and base_score > 0:
        implied = float(base_score) * (1.0 - factor)
        candidates = (0.0, float(RELATIVE_STRENGTH_MILD_PENALTY), float(RELATIVE_STRENGTH_HARD_PENALTY))
        return min(candidates, key=lambda p: abs(p - implied))
    if factor <= 0.70:
        return RELATIVE_STRENGTH_HARD_PENALTY
    return RELATIVE_STRENGTH_MILD_PENALTY


def score_under_current_scheme(
    sub_scores: Optional[dict],
    market_correction_factor=None,
    fallback_score=None,
    *,
    relative_strength_penalty=None,
    score_version: Optional[str] = None,
) -> Optional[float]:
    """
    Re-score a stored row under the CURRENT weights, so the band series is on
    one scale regardless of when the snapshot was taken.

    Uses `relative_strength_penalty` directly when present; otherwise recovers
    it from `market_correction_factor` (handling both legacy multiplicative
    rows and additive-era equivalent multipliers). Falls back to the stored
    score when components are absent.
    """
    if not isinstance(sub_scores, dict) or not sub_scores:
        return fallback_score if isinstance(fallback_score, (int, float)) else None
    numerator = 0.0
    denominator = 0.0
    for key, weight in WEIGHTS.items():
        value = sub_scores.get(key)
        if isinstance(value, (int, float)):
            numerator += float(value) * weight
            denominator += weight
    if denominator <= 0:
        return fallback_score if isinstance(fallback_score, (int, float)) else None
    base = 100.0 * numerator / denominator
    if isinstance(relative_strength_penalty, (int, float)):
        penalty = float(relative_strength_penalty)
    else:
        penalty = relative_strength_penalty_from_factor(
            market_correction_factor,
            base_score=base,
            score_version=score_version,
        )
    return round(max(0.0, base - penalty), 1)


def build_performance_payload(
    snapshots: List[Tuple[str, dict]],
    forward_returns: Dict[Tuple[str, str], Dict[int, dict]],
    *,
    retention_days: int = 90,
    dedupe_by_date: bool = True,
) -> dict:
    """
    Combine snapshot metadata with pre-computed forward returns into the
    `data/performance.json` payload.

    Args:
      snapshots: list of (snapshot_label, scan_payload) e.g.
                 [("2026-07-18-pm", {...}), ...] sorted ascending.
      forward_returns: dict keyed by (snapshot_label, symbol) -> {5: {...},
                 10: {...}, 20: {...}}. Each per-window dict has shape
                 {"stock_return_pct": float|None,
                  "index_return_pct": float|None,
                  "excess_return_pct": float|None,
                  "untrackable": bool,
                  "reason": str|None}.

    Returns a JSON-serialisable dict with five sections:
      - windows:    aggregated stats by (window, score_bucket)
      - by_regime:  aggregated stats by (window, regime) — calibration input
      - per_scan:   per-snapshot cohort stats (by window, with regime tag)
      - per_name:   raw labelled rows (snapshot, symbol, score, bucket,
                    regime, confirmation, windows) — calibration raw material
      - meta:       config + trackable / untrackable / window_not_closed counts
    """
    if dedupe_by_date:
        snapshots = dedupe_snapshots_by_date(snapshots)

    per_window_buckets: Dict[int, Dict[str, List[float]]] = {
        w: _empty_bucket_map() for w in WINDOWS
    }
    per_window_untrackable: Dict[int, int] = {w: 0 for w in WINDOWS}
    per_window_trackable: Dict[int, int] = {w: 0 for w in WINDOWS}
    per_window_not_closed: Dict[int, int] = {w: 0 for w in WINDOWS}
    per_window_reasons: Dict[int, Counter] = {w: Counter() for w in WINDOWS}
    by_regime_buckets: Dict[int, Dict[str, List[float]]] = {
        w: {"risk_on": [], "neutral": [], "risk_off": [], "unknown": []}
        for w in WINDOWS
    }
    # Bucket x regime cross-tab (1.4.0 drawer table): per window,
    # per score bucket, per regime — {w: {bucket: {regime: [excess, ...]}}}
    by_regime_cross: Dict[int, Dict[str, Dict[str, List[float]]]] = {
        w: {b: {rg: [] for rg in ("risk_on", "neutral", "risk_off", "unknown")}
            for b in BUCKET_ORDER}
        for w in WINDOWS
    }
    per_scan: List[dict] = []
    per_name: List[dict] = []

    for label, scan in snapshots:
        passed = [s for s in scan.get("stocks", []) if s.get("gate_pass")]
        scan_regime = _scan_regime(scan)
        bucket_excess: Dict[int, Dict[str, List[float]]] = {
            w: _empty_bucket_map() for w in WINDOWS
        }
        for s in passed:
            sym = s.get("symbol")
            key = (label, sym)
            fetches = forward_returns.get(key, {})
            # One scale for the whole history — see score_under_current_scheme.
            scored = score_under_current_scheme(
                s.get("sub_scores"),
                s.get("market_correction_factor"),
                fallback_score=s.get("swing_score"),
                relative_strength_penalty=s.get("relative_strength_penalty"),
                score_version=s.get("score_version"),
            )
            bucket = score_bucket(scored)
            confirmation = s.get("confirmation_state") or "unknown"
            name_row = {
                "snapshot": label,
                "symbol": sym,
                # `score` is the CURRENT-scheme value used for bucketing;
                # `stored_score` is what the scan actually published, kept for
                # audit and for detecting future re-scoring drift.
                "score": scored,
                "stored_score": s.get("swing_score"),
                "score_version": s.get("score_version"),
                "bucket": bucket,
                "regime": scan_regime,
                "confirmation": confirmation,
                "relative_strength_penalty": s.get("relative_strength_penalty"),
                "market_correction_factor": s.get("market_correction_factor"),
                "market_index_pct_from_ema200": s.get("market_index_pct_from_ema200"),
                # 1.5.0 feedback loop: raw component scores + the weights
                # regime that produced them, so evaluate_feedback.py can
                # re-score history under candidate weight sets.
                "sub_scores": s.get("sub_scores") if isinstance(s.get("sub_scores"), dict) else None,
                "windows": {},
            }
            for w in WINDOWS:
                fr = fetches.get(w)
                reason = (fr.get("reason") if fr else "no_data")
                excess = fr.get("excess_return_pct") if fr else None
                untrackable = True if not fr else bool(fr.get("untrackable"))
                # window_not_closed: expected for recent snapshots — not a failure.
                if reason == WINDOW_NOT_CLOSED or (
                    fr and fr.get("reason") == WINDOW_NOT_CLOSED
                ):
                    per_window_not_closed[w] += 1
                    per_window_reasons[w][WINDOW_NOT_CLOSED] += 1
                    name_row["windows"][_window_label(w)] = {
                        "excess_return_pct": None,
                        "untrackable": False,
                        "reason": WINDOW_NOT_CLOSED,
                    }
                    continue
                if not fr or untrackable or excess is None:
                    per_window_untrackable[w] += 1
                    rsn = reason or "no_data"
                    per_window_reasons[w][rsn] += 1
                    name_row["windows"][_window_label(w)] = {
                        "excess_return_pct": None,
                        "untrackable": True,
                        "reason": rsn,
                    }
                    continue
                per_window_trackable[w] += 1
                per_window_buckets[w][bucket].append(excess)
                bucket_excess[w][bucket].append(excess)
                by_regime_buckets[w][scan_regime].append(excess)
                by_regime_cross[w][bucket][scan_regime].append(excess)
                name_row["windows"][_window_label(w)] = {
                    "excess_return_pct": excess,
                    "untrackable": False,
                    "reason": None,
                }
            per_name.append(name_row)

        cohort_summary = {
            "date": label,
            "passed_count": len(passed),
            "regime": scan_regime,
            "windows": {},
        }
        for w in WINDOWS:
            all_excess: List[float] = []
            for vals in bucket_excess[w].values():
                all_excess.extend(vals)
            cohort_summary["windows"][_window_label(w)] = {
                "n": len(all_excess),
                "stats": cohort_stats(all_excess),
            }
        per_scan.append(cohort_summary)

    out_windows = {}
    for w in WINDOWS:
        bucket_stats = {}
        for b, vals in per_window_buckets[w].items():
            bucket_stats[b] = cohort_stats(vals)
        regime_bucket_stats = {}
        for b in BUCKET_ORDER:
            regime_bucket_stats[b] = {
                rg: cohort_stats(vals)
                for rg, vals in by_regime_cross[w][b].items()
            }
        out_windows[_window_label(w)] = {
            "buckets": bucket_stats,
            # Bucket x regime cross-tab for the drawer evidence table.
            # Regime cohorts are small — cells carry their own n so the
            # frontend can suppress below its floor.
            "by_regime_buckets": regime_bucket_stats,
            "trackable_count": per_window_trackable[w],
            "untrackable_count": per_window_untrackable[w],
            "window_not_closed_count": per_window_not_closed[w],
            "reasons": dict(per_window_reasons[w]),
        }

    out_by_regime = {}
    for w in WINDOWS:
        regime_stats = {}
        for rg, vals in by_regime_buckets[w].items():
            regime_stats[rg] = cohort_stats(vals)
        out_by_regime[_window_label(w)] = regime_stats

    return {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "retention_days": retention_days,
        "windows": out_windows,
        "by_regime": out_by_regime,
        "per_scan": per_scan,
        "per_name": per_name,
        "meta": {
            "snapshots_used": len(snapshots),
            "total_passed": sum(
                len([s for s in scan.get("stocks", []) if s.get("gate_pass")])
                for _, scan in snapshots
            ),
            "windows": WINDOWS,
            "regimes": ["risk_on", "neutral", "risk_off", "unknown"],
            "bucket_scheme": BUCKET_SCHEME,
            # Schemes that ever produced a committed performance.json.
            # per_name bucket labels are computed at build time with the
            # CURRENT scheme — regeneration re-buckets history from the
            # stored scores (lossless: score is the immutable source of
            # truth; score_bucket_pass_v2 is retained for old-scheme views).
            "bucket_scheme_history": ["pass_v2", "pass_v3", "pass_v4"],
            # `per_name[].score` is re-scored from the stored components under
            # the CURRENT weights so the band series is on one scale; the value
            # the scan published is kept in `stored_score`.
            "score_rescoring": "per_name.score = current WEIGHTS + additive RS penalty, "
                               "recomputed from sub_scores; stored_score keeps the published value",
            "scan_phases": sorted(
                {infer_scan_phase(scan) for _, scan in snapshots}
            ),
            "cohort_policy": (
                "one cohort per trading date (pm snapshot wins)"
                if dedupe_by_date
                else "one cohort per snapshot (am and pm counted separately)"
            ),
            "buckets": [b for b in BUCKET_ORDER if b != "unknown"],
            "trackable_count": { _window_label(w): per_window_trackable[w] for w in WINDOWS },
            "untrackable_count": { _window_label(w): per_window_untrackable[w] for w in WINDOWS },
            "window_not_closed_count": {
                _window_label(w): per_window_not_closed[w] for w in WINDOWS
            },
        },
    }


def per_name_path_for(output_path: str) -> str:
    """Companion file that carries the (large) per-name rows."""
    base, ext = os.path.splitext(output_path)
    return f"{base}-per-name{ext or '.json'}"


def load_per_name_rows(payload_or_path, path_hint: Optional[str] = None) -> List[dict]:
    """
    Return the per-name labelled rows for a performance payload.

    The payload is SPLIT on write: `performance.json` carries the aggregates
    (windows / by_regime / per_scan / meta, ~60 KB) and
    `performance-per-name.json` carries the raw per-name rows (~2.2 MB, 70% of
    the old file). The dashboard only needs the rows for its per-symbol lookup,
    so serving them in the main payload made every visitor download 2.2 MB to
    read one summary number.

    Accepts either a parsed dict (with an optional `path_hint` to find the
    companion) or a path to the main payload. Falls back to an embedded
    `per_name` array so older payloads and fixtures keep working.
    """
    if isinstance(payload_or_path, dict):
        payload = payload_or_path
        path = path_hint
    else:
        path = str(payload_or_path)
        try:
            with open(path, "r") as f:
                payload = json.load(f)
        except (OSError, json.JSONDecodeError):
            return []

    rows = payload.get("per_name")
    if isinstance(rows, list) and rows:
        return rows

    if path:
        companion = per_name_path_for(path)
        try:
            with open(companion, "r") as f:
                side = json.load(f)
            side_rows = side.get("per_name") if isinstance(side, dict) else side
            if isinstance(side_rows, list):
                return side_rows
        except (OSError, json.JSONDecodeError):
            pass
    return []


def write_performance_payload(payload: dict, output_path: str) -> str:
    """
    Write the aggregates to `output_path` and the per-name rows to a companion.

    Returns the companion path. See `load_per_name_rows` for why the split
    exists: the rows are 70% of the payload and only one collapsed panel on the
    dashboard uses them.
    """
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)

    main = {k: v for k, v in payload.items() if k != "per_name"}
    main["per_name_file"] = os.path.basename(per_name_path_for(output_path))
    main["per_name_count"] = len(payload.get("per_name") or [])
    with open(output_path, "w") as f:
        json.dump(main, f, indent=2, ensure_ascii=False)

    side_path = per_name_path_for(output_path)
    side = {
        "generated_at": payload.get("generated_at"),
        "retention_days": payload.get("retention_days"),
        "per_name": payload.get("per_name") or [],
    }
    with open(side_path, "w") as f:
        json.dump(side, f, separators=(",", ":"), ensure_ascii=False)
    return side_path


# --- Pure helpers (unit-tested, no network) ---------------------------------


def session_index_dates(session_dates: Sequence[datetime.date]) -> List[datetime.date]:
    """Return sorted unique session dates."""
    return sorted(set(session_dates))


def t_plus_session(
    sessions: Sequence[datetime.date],
    scan_date: datetime.date,
    window: int,
    *,
    scan_phase: str = "post_close",
) -> Optional[datetime.date]:
    """
    Map scan_date + T+window trading sessions using an ordered session calendar.

    `scan_phase` decides what T+0 means, which is the difference between a
    correct and a systematically-shifted forward return:

      - `post_close` (default): the scan ran after that session's close, so the
        stored price *is* the T+0 close. Snap to the first session on or after
        scan_date (a Saturday snapshot still uses Monday).
      - `pre_open`: the scan ran before the open, so its prices are the
        *previous* close. T+0 must be the last session strictly *before*
        scan_date, otherwise day one is silently dropped and every cohort is
        shifted by one session.

    A correctly-timed 09:00 IST scan is pre-open, which is why this matters.
    """
    if not sessions or window < 0:
        return None
    sess = list(sessions)

    if scan_phase == "pre_open":
        prior = [d for d in sess if d < scan_date]
        if not prior:
            return None
        start_i = sess.index(prior[-1])
    else:
        start_i = None
        for i, d in enumerate(sess):
            if d >= scan_date:
                start_i = i
                break
        if start_i is None:
            return None

    target_i = start_i + window
    if target_i >= len(sess):
        return None
    return sess[target_i]


def closes_dict_from_frame(df) -> Dict[str, float]:
    """
    Extract {YYYY-MM-DD: close} from a yfinance-like DataFrame.
    Handles MultiIndex columns (single-ticker download quirk).
    """
    if df is None:
        return {}
    try:
        empty = df.empty
    except Exception:
        return {}
    if empty:
        return {}

    close_col = None
    cols = getattr(df, "columns", None)
    if cols is None:
        return {}

    # MultiIndex: ('Close', 'RELIANCE.NS') or ('RELIANCE.NS', 'Close')
    if getattr(cols, "nlevels", 1) > 1:
        for c in cols:
            parts = [str(p) for p in (c if isinstance(c, tuple) else (c,))]
            if any(p == "Close" for p in parts):
                close_col = c
                break
    else:
        if "Close" in cols:
            close_col = "Close"
        else:
            # case-insensitive fallback
            for c in cols:
                if str(c).lower() == "close":
                    close_col = c
                    break
    if close_col is None:
        return {}

    out: Dict[str, float] = {}
    try:
        series = df[close_col]
    except Exception:
        return {}
    for idx, val in series.items():
        try:
            if val is None:
                continue
            # pandas NA
            if val != val:  # NaN
                continue
            if hasattr(idx, "strftime"):
                key = idx.strftime("%Y-%m-%d")
            else:
                key = str(idx)[:10]
            out[key] = float(val)
        except (TypeError, ValueError):
            continue
    return out


def cache_entry_usable(entry: Optional[dict], *, min_end_date: str) -> bool:
    """
    True when a prices_cache entry has non-empty closes and covers at least
    min_end_date. Empty closes are never usable (anti-poison).
    """
    if not entry or not isinstance(entry, dict):
        return False
    closes = entry.get("closes") or {}
    if not closes:
        return False
    end = entry.get("end_date") or ""
    actual_end = max(closes.keys()) if closes else ""
    # The metadata is advisory; the returned close dates are authoritative.
    # Older cache entries recorded the requested end date even when yfinance
    # returned only history through the current session.
    return end >= min_end_date and actual_end >= min_end_date


# --- Live forward-return computation (yfinance) -----------------------------


def _default_download(tickers: List[str], start: str, end: str):
    """Batch yfinance download. end is exclusive (yfinance convention)."""
    import yfinance as yf

    if not tickers:
        return None
    if len(tickers) == 1:
        return yf.download(
            tickers[0],
            start=start,
            end=end,
            progress=False,
            auto_adjust=True,
            threads=False,
        )
    return yf.download(
        tickers,
        start=start,
        end=end,
        progress=False,
        auto_adjust=True,
        group_by="ticker",
        threads=False,
    )


def _split_batch_frame(df, tickers: List[str]) -> Dict[str, Dict[str, float]]:
    """Split a batch (or single) download frame into per-ticker close dicts."""
    out: Dict[str, Dict[str, float]] = {tk: {} for tk in tickers}
    if df is None:
        return out
    try:
        if df.empty:
            return out
    except Exception:
        return out

    cols = df.columns
    # Single ticker: flat or MultiIndex with one symbol
    if len(tickers) == 1:
        out[tickers[0]] = closes_dict_from_frame(df)
        return out

    # group_by=ticker → top level is ticker
    if getattr(cols, "nlevels", 1) > 1:
        level0 = list(cols.get_level_values(0).unique())
        for tk in tickers:
            if tk in level0:
                try:
                    sub = df[tk]
                except Exception:
                    sub = None
                out[tk] = closes_dict_from_frame(sub)
            else:
                # Sometimes level order is OHLCV first
                out[tk] = closes_dict_from_frame(df)
        # If every ticker empty, try column-sliced Close MultiIndex
        if all(not v for v in out.values()) and "Close" in level0:
            try:
                close_df = df["Close"]
                for tk in tickers:
                    if tk in close_df.columns:
                        series = close_df[tk]
                        tmp = series.to_frame(name="Close")
                        out[tk] = closes_dict_from_frame(tmp)
            except Exception:
                pass
        return out

    # Flat multi-ticker is unusual; best-effort single Close shared
    shared = closes_dict_from_frame(df)
    if len(tickers) == 1:
        out[tickers[0]] = shared
    return out


def fetch_forward_returns(
    snapshots: List[Tuple[str, dict]],
    *,
    cache_dir: Optional[str] = None,
    no_cache: bool = False,
    today: Optional[datetime.date] = None,
    download_fn: Optional[Callable[[List[str], str, str], object]] = None,
    max_attempts: int = 3,
    dedupe_by_date: bool = True,
    scan_phase: Optional[str] = None,
) -> Dict[Tuple[str, str], Dict[int, dict]]:
    """
    For each (snapshot_label, symbol) where the stock gate-passed, fetch
    closing prices and compute per-name excess returns vs ^NSEI.

    download_fn: injectable (tickers, start, end) -> DataFrame for tests.
    today: injectable "as of" date for window_not_closed (default: UTC today).
    dedupe_by_date: keep one cohort per trading date (the pm snapshot wins).
        Both daily runs currently land after the close, so counting am and pm
        as independent cohorts double-counts the same session.
    scan_phase: "post_close" / "pre_open", or None (default) to infer it per
        snapshot from its `generated_at` — see infer_scan_phase.
    """
    from yf_retry import call_with_retry, is_rate_limit_error

    download = download_fn or _default_download
    as_of = today or datetime.datetime.now(datetime.timezone.utc).date()

    cache_path = os.path.join(cache_dir, "performance_prices.json") if cache_dir else None
    prices_cache: Dict[str, dict] = {}
    if cache_path and os.path.exists(cache_path) and not no_cache:
        try:
            with open(cache_path, "r") as f:
                prices_cache = json.load(f)
        except (OSError, json.JSONDecodeError):
            prices_cache = {}

    if dedupe_by_date:
        snapshots = dedupe_snapshots_by_date(snapshots)

    # Global date range covering all snapshots + T+20 buffer
    scan_dates: List[datetime.date] = []
    work: List[Tuple[str, dict, datetime.date, List[dict]]] = []
    for label, scan in snapshots:
        generated_at = (scan.get("generated_at") or "")[:10]
        try:
            scan_date = datetime.date.fromisoformat(generated_at)
        except ValueError:
            continue
        passed = [s for s in scan.get("stocks", []) if s.get("gate_pass")]
        if not passed:
            continue
        scan_dates.append(scan_date)
        work.append((label, scan, scan_date, passed))

    if not work:
        return {}

    global_start = min(scan_dates) - datetime.timedelta(days=5)
    # T+20 ≈ 28 calendar days + holiday buffer; exclusive end needs +1
    global_end = max(scan_dates) + datetime.timedelta(days=45)
    # Always fetch through as_of+1 so open windows can resolve later
    if global_end <= as_of:
        global_end = as_of + datetime.timedelta(days=2)
    end_exclusive = global_end + datetime.timedelta(days=1)
    min_end_iso = global_end.isoformat()

    all_tickers: set = set()
    for _, _, _, passed in work:
        for s in passed:
            all_tickers.add(s.get("yf_ticker") or f"{s.get('symbol')}.NS")
    all_tickers.add("^NSEI")
    ticker_list = sorted(all_tickers)

    closes_by_ticker: Dict[str, Dict[str, float]] = {}
    need_fetch: List[str] = []
    for tk in ticker_list:
        entry = prices_cache.get(tk)
        if not no_cache and cache_entry_usable(entry, min_end_date=min_end_iso):
            closes_by_ticker[tk] = dict(entry.get("closes") or {})
        else:
            need_fetch.append(tk)

    def _fetch_batch(batch: List[str]) -> Dict[str, Dict[str, float]]:
        def _once():
            df = download(batch, global_start.isoformat(), end_exclusive.isoformat())
            return _split_batch_frame(df, batch)

        try:
            result = call_with_retry(
                _once,
                max_attempts=max_attempts,
                base_delay_s=2.0,
                retryable_result=lambda d: all(not v for v in d.values()),
            )
        except Exception as exc:
            if is_rate_limit_error(exc):
                print(f"performance: rate-limited fetching {len(batch)} tickers: {exc}")
            else:
                print(f"performance: download failed for {len(batch)} tickers: {exc}")
            return {tk: {} for tk in batch}
        return result

    # Chunk to keep request size reasonable
    CHUNK = 40
    for i in range(0, len(need_fetch), CHUNK):
        batch = need_fetch[i : i + CHUNK]
        fetched = _fetch_batch(batch)
        for tk, closes in fetched.items():
            closes_by_ticker[tk] = closes
            # Never cache empty closes (anti-poison)
            if closes:
                actual_end = max(closes.keys())
                prices_cache[tk] = {
                    "end_date": actual_end,
                    "closes": closes,
                    "ok": True,
                }
            elif tk in prices_cache and not (prices_cache[tk].get("closes")):
                # Drop poisoned empty entries
                prices_cache.pop(tk, None)
        # Courtesy pause between chunks
        if i + CHUNK < len(need_fetch) and download_fn is None:
            time.sleep(0.4)

    if cache_path:
        try:
            os.makedirs(os.path.dirname(cache_path) or ".", exist_ok=True)
            with open(cache_path, "w") as f:
                json.dump(prices_cache, f)
        except OSError:
            pass

    # Trading calendar from Nifty session dates (union with any stock dates)
    nifty_closes = closes_by_ticker.get("^NSEI") or {}
    session_set = set()
    for d_str in nifty_closes.keys():
        try:
            session_set.add(datetime.date.fromisoformat(d_str))
        except ValueError:
            pass
    if not session_set:
        # Fallback: union of all ticker dates
        for closes in closes_by_ticker.values():
            for d_str in closes.keys():
                try:
                    session_set.add(datetime.date.fromisoformat(d_str))
                except ValueError:
                    pass
    sessions = session_index_dates(session_set)

    def _close_on(tk: str, session: Optional[datetime.date]) -> Optional[float]:
        if session is None:
            return None
        series = closes_by_ticker.get(tk) or {}
        # Exact session, then walk forward up to 3 sessions in calendar
        for offset in range(0, 4):
            d = session + datetime.timedelta(days=offset)
            v = series.get(d.isoformat())
            if v is not None:
                return v
        return None

    out: Dict[Tuple[str, str], Dict[int, dict]] = {}

    for label, scan, scan_date, passed in work:
        # Phase is per snapshot, not per run: a pre-open morning scan and a
        # post-close evening scan need different T+0 anchoring.
        phase = scan_phase or infer_scan_phase(scan)
        index_start_sess = t_plus_session(sessions, scan_date, 0, scan_phase=phase)
        index_start = _close_on("^NSEI", index_start_sess)

        for s in passed:
            sym = s.get("symbol")
            tk = s.get("yf_ticker") or f"{sym}.NS"
            stock_start = _close_on(tk, index_start_sess)
            per_window: Dict[int, dict] = {}

            for w in WINDOWS:
                end_sess = t_plus_session(sessions, scan_date, w, scan_phase=phase)
                if end_sess is None or end_sess > as_of:
                    per_window[w] = {
                        "stock_return_pct": None,
                        "index_return_pct": None,
                        "excess_return_pct": None,
                        "untrackable": False,
                        "reason": WINDOW_NOT_CLOSED,
                    }
                    continue

                stock_end = _close_on(tk, end_sess)
                index_end = _close_on("^NSEI", end_sess)

                if stock_start is None or stock_end is None:
                    per_window[w] = {
                        "stock_return_pct": None,
                        "index_return_pct": None,
                        "excess_return_pct": None,
                        "untrackable": True,
                        "reason": "missing_stock_price",
                    }
                    continue
                sr = (stock_end / stock_start - 1) * 100
                if index_start is None or index_end is None:
                    per_window[w] = {
                        "stock_return_pct": round(sr, 2),
                        "index_return_pct": None,
                        "excess_return_pct": None,
                        "untrackable": True,
                        "reason": "missing_index_price",
                    }
                    continue
                ir = (index_end / index_start - 1) * 100
                per_window[w] = {
                    "stock_return_pct": round(sr, 2),
                    "index_return_pct": round(ir, 2),
                    "excess_return_pct": round(sr - ir, 2),
                    "untrackable": False,
                    "reason": None,
                }
            out[(label, sym)] = per_window

    return out


def outcome_quality_ok(payload: dict, *, min_trackable_t5: int = 1) -> Tuple[bool, str]:
    """
    True when the payload has enough T+5 trackable rows for a quality gate.
    Used by compute_performance.py to fail loudly instead of committing
    empty truth.
    """
    meta = payload.get("meta") or {}
    snapshots = meta.get("snapshots_used") or 0
    if snapshots == 0:
        return True, "no_snapshots"
    t5 = (meta.get("trackable_count") or {}).get("T+5", 0)
    not_closed = (meta.get("window_not_closed_count") or {}).get("T+5", 0)
    untrack = (meta.get("untrackable_count") or {}).get("T+5", 0)
    # If everything is simply not closed yet, that is OK (brand-new history).
    if t5 == 0 and untrack == 0 and not_closed > 0:
        return True, "all_windows_open"
    if t5 < min_trackable_t5 and untrack > 0:
        return False, (
            f"T+5 trackable_count={t5} untrackable={untrack} "
            f"window_not_closed={not_closed} — outcome fetch looks broken"
        )
    return True, f"T+5 trackable={t5}"
