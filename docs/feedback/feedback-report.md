# Feedback loop report

_Generated 2027-01-02 from 1667 closed rows (of 1930). IN-SAMPLE — read with the promotion checklist, not instead of it._

## Sub-score rank IC — T+5

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.054 | [-0.097, -0.007] | 1667 | yes |
| drawdown_sweetspot | 0.009 | [-0.039, 0.059] | 1667 | yes |
| oversold_positioning | -0.043 | [-0.088, 0.002] | 1667 | yes |
| quality_composite | -0.015 | [-0.057, 0.031] | 1667 | yes |
| valuation_compression | -0.057 | [-0.113, -0.005] | 1394 | yes |
| volume_capitulation | 0.053 | [0.006, 0.097] | 1667 | yes |

## Sub-score rank IC — T+10

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.003 | [-0.06, 0.051] | 1497 | yes |
| drawdown_sweetspot | 0.014 | [-0.03, 0.065] | 1497 | yes |
| oversold_positioning | -0.066 | [-0.122, -0.016] | 1497 | yes |
| quality_composite | -0.028 | [-0.074, 0.022] | 1497 | yes |
| valuation_compression | -0.037 | [-0.094, 0.022] | 1257 | yes |
| volume_capitulation | 0.146 | [0.096, 0.194] | 1497 | yes |

## Sub-score rank IC — T+20

| Sub-score | IC | 95% CI | n | usable |
|---|---|---|---|---|
| conviction_holding | -0.039 | [-0.09, 0.018] | 1453 | yes |
| drawdown_sweetspot | -0.007 | [-0.055, 0.046] | 1453 | yes |
| oversold_positioning | -0.042 | [-0.093, 0.005] | 1453 | yes |
| quality_composite | -0.022 | [-0.073, 0.031] | 1453 | yes |
| valuation_compression | -0.097 | [-0.157, -0.047] | 1257 | yes |
| volume_capitulation | 0.116 | [0.055, 0.164] | 1453 | yes |

## Cross-sectional rank IC (per-snapshot mean)

| Sub-score | T+5 mean (t, dates) | T+10 mean (t, dates) | T+20 mean (t, dates) |
|---|---|---|---|
| conviction_holding | -0.045 (t=-1.2, d=38) | -0.057 (t=-1.6, d=33) | -0.155 (t=-3.6, d=31) |
| drawdown_sweetspot | -0.075 (t=-2.0, d=42) | -0.067 (t=-1.8, d=37) | -0.118 (t=-3.6, d=35) |
| oversold_positioning | -0.102 (t=-2.4, d=42) | -0.076 (t=-1.8, d=37) | -0.043 (t=-1.4, d=35) |
| quality_composite | +0.003 (t=+0.1, d=42) | +0.004 (t=+0.1, d=37) | -0.008 (t=-0.2, d=35) |
| valuation_compression | -0.158 (t=-4.5, d=32) | -0.184 (t=-3.9, d=27) | -0.231 (t=-4.2, d=27) |
| volume_capitulation | +0.081 (t=+2.6, d=42) | +0.133 (t=+3.5, d=37) | +0.097 (t=+2.6, d=35) |

## Regime-split rank IC (T+10)

| Sub-score | neutral IC (n) | risk_off IC (n) |
|---|---|---|
| conviction_holding | None (0) | 0.027 (1147) |
| drawdown_sweetspot | None (0) | 0.047 (1147) |
| oversold_positioning | None (0) | -0.027 (1147) |
| quality_composite | None (0) | 0.019 (1147) |
| valuation_compression | None (0) | -0.024 (1021) |
| volume_capitulation | None (0) | 0.157 (1147) |

## Confirmation A/B

| Window | Confirmed mean (n) | Anticipatory mean (n) |
|---|---|---|
| T+5 | -1.8 (210) | -0.72 (1457) |
| T+10 | -2.7 (200) | -2.38 (1297) |
| T+20 | -4.84 (196) | -4.74 (1257) |

## Shadow re-scoring (in-sample)

- Top-band lift vs baseline at T+5: ic_proportional: +1.06pp
- Top-band lift vs baseline at T+10: ic_proportional: +1.49pp
- Top-band lift vs baseline at T+20: ic_proportional: +0.95pp

Full band tables live in `feedback-latest.json` (`shadow.windows`).

## Promotion checklist

- [ ] Out-of-sample: the candidate weights beat baseline on the tracker's top-band mean excess for 4 consecutive weekly runs (not just this in-sample report).
- [ ] The candidate's top-band (74+) T+5 mean CI sits above the baseline's, with n >= 20 in both.
- [ ] No band's hit rate regresses by more than 5 points without a documented trade-off rationale.
- [ ] The weight change is a single commit touching only backend/settings.py WEIGHTS + CHANGELOG.md, so the tracker can attribute the regime change to score_version.
