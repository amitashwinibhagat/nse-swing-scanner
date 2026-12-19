# Feedback loop report

_Generated 2026-12-19 from 2054 closed rows (of 2088). IN-SAMPLE — read with the promotion checklist, not instead of it._

## Sub-score rank IC — T+5

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.03 | [-0.077, 0.011] | 1817 | yes |
| drawdown_sweetspot | 0.001 | [-0.042, 0.046] | 2054 | yes |
| oversold_positioning | -0.037 | [-0.076, 0.003] | 2054 | yes |
| quality_composite | -0.004 | [-0.046, 0.039] | 2054 | yes |
| valuation_compression | -0.011 | [-0.056, 0.036] | 1763 | yes |
| volume_capitulation | 0.059 | [0.015, 0.104] | 2054 | yes |

## Sub-score rank IC — T+10

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | 0.013 | [-0.037, 0.059] | 1791 | yes |
| drawdown_sweetspot | 0.002 | [-0.049, 0.043] | 2028 | yes |
| oversold_positioning | -0.035 | [-0.08, 0.014] | 2028 | yes |
| quality_composite | -0.013 | [-0.057, 0.035] | 2028 | yes |
| valuation_compression | 0.012 | [-0.035, 0.064] | 1763 | yes |
| volume_capitulation | 0.107 | [0.064, 0.153] | 2028 | yes |

## Sub-score rank IC — T+20

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.005 | [-0.054, 0.043] | 1589 | yes |
| drawdown_sweetspot | 0.029 | [-0.018, 0.074] | 1826 | yes |
| oversold_positioning | -0.023 | [-0.074, 0.023] | 1826 | yes |
| quality_composite | 0.027 | [-0.027, 0.078] | 1826 | yes |
| valuation_compression | -0.016 | [-0.074, 0.032] | 1635 | yes |
| volume_capitulation | 0.112 | [0.067, 0.163] | 1826 | yes |

## Cross-sectional rank IC (per-snapshot mean)

| Sub-score | T+5 mean (t, dates) | T+10 mean (t, dates) | T+20 mean (t, dates) |
|---|---|---|---|
| conviction_holding | -0.015 (t=-0.4, d=36) | -0.041 (t=-1.2, d=35) | -0.050 (t=-1.3, d=24) |
| drawdown_sweetspot | -0.071 (t=-2.1, d=47) | -0.060 (t=-1.9, d=46) | -0.018 (t=-0.7, d=35) |
| oversold_positioning | -0.097 (t=-2.5, d=47) | -0.068 (t=-1.9, d=46) | -0.062 (t=-2.2, d=35) |
| quality_composite | +0.016 (t=+0.5, d=47) | +0.014 (t=+0.5, d=46) | +0.011 (t=+0.3, d=35) |
| valuation_compression | -0.063 (t=-1.9, d=37) | -0.092 (t=-2.1, d=37) | -0.006 (t=-0.1, d=30) |
| volume_capitulation | +0.092 (t=+3.3, d=47) | +0.106 (t=+3.4, d=46) | +0.083 (t=+3.2, d=35) |

## Regime-split rank IC (T+10)

| Sub-score | neutral IC (n) | risk_off IC (n) |
|---|---|---|
| conviction_holding | None (0) | 0.045 (1467) |
| drawdown_sweetspot | None (0) | 0.025 (1704) |
| oversold_positioning | None (0) | -0.003 (1704) |
| quality_composite | None (0) | 0.019 (1704) |
| valuation_compression | None (0) | 0.034 (1527) |
| volume_capitulation | None (0) | 0.106 (1704) |

## Confirmation A/B

| Window | Confirmed mean (n) | Anticipatory mean (n) |
|---|---|---|
| T+5 | -1.43 (276) | -0.65 (1778) |
| T+10 | -2.17 (274) | -2.1 (1754) |
| T+20 | -4.65 (259) | -5.33 (1567) |

## Shadow re-scoring (in-sample)

- Top-band lift vs baseline at T+5: ic_proportional: +0.76pp
- Top-band lift vs baseline at T+10: ic_proportional: +1.21pp
- Top-band lift vs baseline at T+20: ic_proportional: +0.84pp

Full band tables live in `feedback-latest.json` (`shadow.windows`).

## Promotion checklist

- [ ] Out-of-sample: the candidate weights beat baseline on the tracker's top-band mean excess for 4 consecutive weekly runs (not just this in-sample report).
- [ ] The candidate's top-band (74+) T+5 mean CI sits above the baseline's, with n >= 20 in both.
- [ ] No band's hit rate regresses by more than 5 points without a documented trade-off rationale.
- [ ] The weight change is a single commit touching only backend/settings.py WEIGHTS + CHANGELOG.md, so the tracker can attribute the regime change to score_version.
