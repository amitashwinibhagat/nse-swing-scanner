# Feedback loop report

_Generated 2026-12-12 from 2343 closed rows (of 2369). IN-SAMPLE — read with the promotion checklist, not instead of it._

## Sub-score rank IC — T+5

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.015 | [-0.064, 0.03] | 1903 | yes |
| drawdown_sweetspot | -0.021 | [-0.062, 0.019] | 2343 | yes |
| oversold_positioning | -0.029 | [-0.065, 0.013] | 2343 | yes |
| quality_composite | 0.002 | [-0.041, 0.044] | 2343 | yes |
| valuation_compression | -0.007 | [-0.046, 0.038] | 2044 | yes |
| volume_capitulation | 0.03 | [-0.009, 0.073] | 2343 | yes |

## Sub-score rank IC — T+10

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | 0.038 | [-0.003, 0.085] | 1826 | yes |
| drawdown_sweetspot | -0.013 | [-0.057, 0.031] | 2266 | yes |
| oversold_positioning | -0.019 | [-0.063, 0.02] | 2266 | yes |
| quality_composite | 0.005 | [-0.042, 0.051] | 2266 | yes |
| valuation_compression | 0.025 | [-0.015, 0.07] | 2023 | yes |
| volume_capitulation | 0.064 | [0.023, 0.108] | 2266 | yes |

## Sub-score rank IC — T+20

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | 0.011 | [-0.035, 0.065] | 1633 | yes |
| drawdown_sweetspot | 0.02 | [-0.027, 0.067] | 2073 | yes |
| oversold_positioning | -0.021 | [-0.061, 0.018] | 2073 | yes |
| quality_composite | 0.034 | [-0.012, 0.077] | 2073 | yes |
| valuation_compression | 0.017 | [-0.029, 0.065] | 1856 | yes |
| volume_capitulation | 0.06 | [0.018, 0.107] | 2073 | yes |

## Cross-sectional rank IC (per-snapshot mean)

| Sub-score | T+5 mean (t, dates) | T+10 mean (t, dates) | T+20 mean (t, dates) |
|---|---|---|---|
| conviction_holding | -0.006 (t=-0.2, d=35) | +0.005 (t=+0.1, d=30) | -0.011 (t=-0.3, d=21) |
| drawdown_sweetspot | -0.082 (t=-2.6, d=51) | -0.041 (t=-1.4, d=46) | -0.014 (t=-0.6, d=36) |
| oversold_positioning | -0.088 (t=-2.5, d=51) | -0.079 (t=-2.4, d=46) | -0.048 (t=-1.8, d=36) |
| quality_composite | +0.016 (t=+0.6, d=51) | +0.006 (t=+0.2, d=46) | +0.021 (t=+0.9, d=36) |
| valuation_compression | -0.057 (t=-1.9, d=42) | -0.058 (t=-1.6, d=41) | +0.031 (t=+0.9, d=32) |
| volume_capitulation | +0.085 (t=+3.3, d=51) | +0.077 (t=+2.6, d=46) | +0.104 (t=+5.1, d=36) |

## Regime-split rank IC (T+10)

| Sub-score | neutral IC (n) | risk_off IC (n) |
|---|---|---|
| conviction_holding | None (0) | 0.058 (1579) |
| drawdown_sweetspot | None (0) | -0.004 (2019) |
| oversold_positioning | None (0) | -0.011 (2019) |
| quality_composite | None (0) | 0.031 (2019) |
| valuation_compression | None (0) | 0.046 (1808) |
| volume_capitulation | None (0) | 0.063 (2019) |

## Confirmation A/B

| Window | Confirmed mean (n) | Anticipatory mean (n) |
|---|---|---|
| T+5 | -1.08 (333) | -0.41 (2010) |
| T+10 | -1.92 (326) | -1.82 (1940) |
| T+20 | -4.17 (310) | -4.82 (1763) |

## Shadow re-scoring (in-sample)

- Top-band lift vs baseline at T+5: ic_proportional: +0.44pp
- Top-band lift vs baseline at T+10: ic_proportional: +0.59pp
- Top-band lift vs baseline at T+20: ic_proportional: +0.17pp

Full band tables live in `feedback-latest.json` (`shadow.windows`).

## Promotion checklist

- [ ] Out-of-sample: the candidate weights beat baseline on the tracker's top-band mean excess for 4 consecutive weekly runs (not just this in-sample report).
- [ ] The candidate's top-band (74+) T+5 mean CI sits above the baseline's, with n >= 20 in both.
- [ ] No band's hit rate regresses by more than 5 points without a documented trade-off rationale.
- [ ] The weight change is a single commit touching only backend/settings.py WEIGHTS + CHANGELOG.md, so the tracker can attribute the regime change to score_version.
