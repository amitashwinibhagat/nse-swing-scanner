# Feedback loop report

_Generated 2026-12-26 from 1868 closed rows (of 2074). IN-SAMPLE — read with the promotion checklist, not instead of it._

## Sub-score rank IC — T+5

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.034 | [-0.085, 0.014] | 1755 | yes |
| drawdown_sweetspot | 0.012 | [-0.03, 0.054] | 1868 | yes |
| oversold_positioning | -0.043 | [-0.087, -0.0] | 1868 | yes |
| quality_composite | -0.017 | [-0.069, 0.028] | 1868 | yes |
| valuation_compression | -0.029 | [-0.079, 0.024] | 1595 | yes |
| volume_capitulation | 0.057 | [0.006, 0.099] | 1868 | yes |

## Sub-score rank IC — T+10

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | 0.006 | [-0.034, 0.055] | 1755 | yes |
| drawdown_sweetspot | 0.009 | [-0.035, 0.052] | 1868 | yes |
| oversold_positioning | -0.046 | [-0.091, -0.001] | 1868 | yes |
| quality_composite | -0.031 | [-0.078, 0.016] | 1868 | yes |
| valuation_compression | -0.012 | [-0.071, 0.039] | 1595 | yes |
| volume_capitulation | 0.117 | [0.065, 0.157] | 1868 | yes |

## Sub-score rank IC — T+20

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.022 | [-0.066, 0.026] | 1630 | yes |
| drawdown_sweetspot | 0.03 | [-0.014, 0.076] | 1743 | yes |
| oversold_positioning | -0.022 | [-0.072, 0.025] | 1743 | yes |
| quality_composite | 0.006 | [-0.043, 0.058] | 1743 | yes |
| valuation_compression | -0.065 | [-0.112, -0.014] | 1554 | yes |
| volume_capitulation | 0.11 | [0.06, 0.153] | 1743 | yes |

## Cross-sectional rank IC (per-snapshot mean)

| Sub-score | T+5 mean (t, dates) | T+10 mean (t, dates) | T+20 mean (t, dates) |
|---|---|---|---|
| conviction_holding | -0.015 (t=-0.4, d=36) | -0.047 (t=-1.4, d=36) | -0.098 (t=-2.4, d=29) |
| drawdown_sweetspot | -0.068 (t=-1.9, d=42) | -0.062 (t=-1.8, d=42) | -0.053 (t=-1.6, d=35) |
| oversold_positioning | -0.105 (t=-2.5, d=42) | -0.066 (t=-1.7, d=42) | -0.056 (t=-1.9, d=35) |
| quality_composite | -0.001 (t=-0.0, d=42) | -0.003 (t=-0.1, d=42) | +0.016 (t=+0.5, d=35) |
| valuation_compression | -0.104 (t=-3.2, d=32) | -0.145 (t=-3.3, d=32) | -0.166 (t=-3.4, d=30) |
| volume_capitulation | +0.091 (t=+3.0, d=42) | +0.119 (t=+3.5, d=42) | +0.069 (t=+2.1, d=35) |

## Regime-split rank IC (T+10)

| Sub-score | neutral IC (n) | risk_off IC (n) |
|---|---|---|
| conviction_holding | None (0) | 0.038 (1405) |
| drawdown_sweetspot | None (0) | 0.032 (1518) |
| oversold_positioning | None (0) | -0.009 (1518) |
| quality_composite | None (0) | 0.001 (1518) |
| valuation_compression | None (0) | 0.005 (1359) |
| volume_capitulation | None (0) | 0.117 (1518) |

## Confirmation A/B

| Window | Confirmed mean (n) | Anticipatory mean (n) |
|---|---|---|
| T+5 | -1.58 (227) | -0.69 (1641) |
| T+10 | -2.29 (227) | -2.21 (1641) |
| T+20 | -4.54 (215) | -5.24 (1528) |

## Shadow re-scoring (in-sample)

- Top-band lift vs baseline at T+5: ic_proportional: +0.85pp
- Top-band lift vs baseline at T+10: ic_proportional: +1.21pp
- Top-band lift vs baseline at T+20: ic_proportional: +0.88pp

Full band tables live in `feedback-latest.json` (`shadow.windows`).

## Promotion checklist

- [ ] Out-of-sample: the candidate weights beat baseline on the tracker's top-band mean excess for 4 consecutive weekly runs (not just this in-sample report).
- [ ] The candidate's top-band (74+) T+5 mean CI sits above the baseline's, with n >= 20 in both.
- [ ] No band's hit rate regresses by more than 5 points without a documented trade-off rationale.
- [ ] The weight change is a single commit touching only backend/settings.py WEIGHTS + CHANGELOG.md, so the tracker can attribute the regime change to score_version.
