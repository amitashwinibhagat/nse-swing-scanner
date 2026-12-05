# Feedback loop report

_Generated 2026-12-05 from 2585 closed rows (of 2662). IN-SAMPLE — read with the promotion checklist, not instead of it._

## Sub-score rank IC — T+5

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.003 | [-0.045, 0.045] | 1936 | yes |
| drawdown_sweetspot | -0.02 | [-0.061, 0.02] | 2585 | yes |
| oversold_positioning | -0.018 | [-0.053, 0.019] | 2585 | yes |
| quality_composite | 0.004 | [-0.035, 0.047] | 2585 | yes |
| valuation_compression | 0.007 | [-0.036, 0.046] | 2310 | yes |
| volume_capitulation | 0.022 | [-0.017, 0.058] | 2585 | yes |

## Sub-score rank IC — T+10

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | 0.06 | [0.017, 0.104] | 1811 | yes |
| drawdown_sweetspot | -0.015 | [-0.056, 0.027] | 2460 | yes |
| oversold_positioning | -0.018 | [-0.052, 0.027] | 2460 | yes |
| quality_composite | 0.039 | [-0.002, 0.075] | 2460 | yes |
| valuation_compression | 0.06 | [0.019, 0.099] | 2203 | yes |
| volume_capitulation | 0.062 | [0.027, 0.1] | 2460 | yes |

## Sub-score rank IC — T+20

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | 0.019 | [-0.022, 0.063] | 1689 | yes |
| drawdown_sweetspot | 0.008 | [-0.038, 0.049] | 2338 | yes |
| oversold_positioning | 0.001 | [-0.036, 0.041] | 2338 | yes |
| quality_composite | 0.041 | [0.001, 0.09] | 2338 | yes |
| valuation_compression | 0.055 | [0.006, 0.097] | 2095 | yes |
| volume_capitulation | 0.026 | [-0.016, 0.065] | 2338 | yes |

## Cross-sectional rank IC (per-snapshot mean)

| Sub-score | T+5 mean (t, dates) | T+10 mean (t, dates) | T+20 mean (t, dates) |
|---|---|---|---|
| conviction_holding | +0.015 (t=+0.4, d=30) | +0.013 (t=+0.4, d=24) | -0.016 (t=-0.9, d=19) |
| drawdown_sweetspot | -0.073 (t=-2.4, d=52) | -0.023 (t=-0.9, d=46) | -0.010 (t=-0.5, d=37) |
| oversold_positioning | -0.089 (t=-2.6, d=52) | -0.080 (t=-2.6, d=46) | +0.000 (t=+0.0, d=37) |
| quality_composite | +0.018 (t=+0.7, d=52) | +0.040 (t=+1.8, d=46) | +0.045 (t=+2.4, d=37) |
| valuation_compression | -0.028 (t=-1.0, d=47) | +0.029 (t=+1.2, d=41) | +0.059 (t=+2.4, d=37) |
| volume_capitulation | +0.063 (t=+2.8, d=52) | +0.111 (t=+4.3, d=46) | +0.096 (t=+6.2, d=37) |

## Regime-split rank IC (T+10)

| Sub-score | neutral IC (n) | risk_off IC (n) |
|---|---|---|
| conviction_holding | None (0) | 0.07 (1689) |
| drawdown_sweetspot | None (0) | -0.009 (2338) |
| oversold_positioning | None (0) | -0.008 (2338) |
| quality_composite | None (0) | 0.039 (2338) |
| valuation_compression | None (0) | 0.068 (2095) |
| volume_capitulation | None (0) | 0.056 (2338) |

## Confirmation A/B

| Window | Confirmed mean (n) | Anticipatory mean (n) |
|---|---|---|
| T+5 | -1.05 (349) | -0.37 (2236) |
| T+10 | -1.79 (341) | -1.73 (2119) |
| T+20 | -3.76 (322) | -4.36 (2016) |

## Shadow re-scoring (in-sample)

- Top-band lift vs baseline at T+5: ic_proportional: +0.20pp
- Top-band lift vs baseline at T+10: ic_proportional: -0.27pp
- Top-band lift vs baseline at T+20: ic_proportional: -1.13pp

Full band tables live in `feedback-latest.json` (`shadow.windows`).

## Promotion checklist

- [ ] Out-of-sample: the candidate weights beat baseline on the tracker's top-band mean excess for 4 consecutive weekly runs (not just this in-sample report).
- [ ] The candidate's top-band (74+) T+5 mean CI sits above the baseline's, with n >= 20 in both.
- [ ] No band's hit rate regresses by more than 5 points without a documented trade-off rationale.
- [ ] The weight change is a single commit touching only backend/settings.py WEIGHTS + CHANGELOG.md, so the tracker can attribute the regime change to score_version.
