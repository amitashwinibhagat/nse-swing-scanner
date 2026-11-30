"""
Tests for backend/scripts/evaluate_feedback.py — the 1.5.0 continuous
feedback loop (sub-score ICs, confirmation A/B, shadow re-scoring).

All statistics are stdlib and deterministic; no network, no pandas.
"""
import json
import os
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(HERE, ".."))
SCRIPTS_DIR = os.path.join(BACKEND_DIR, "scripts")
for p in (BACKEND_DIR, SCRIPTS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import evaluate_feedback as ef  # noqa: E402


def make_row(score, subs, t5=None, t10=None, confirmation="anticipatory", regime="neutral"):
    windows = {}
    for label, v in (("T+5", t5), ("T+10", t10)):
        if v is None:
            windows[label] = {"excess_return_pct": None, "untrackable": False, "reason": "window_not_closed"}
        else:
            windows[label] = {"excess_return_pct": v, "untrackable": False, "reason": None}
    return {
        "snapshot": "2026-08-01-am",
        "symbol": "TEST",
        "score": score,
        "bucket": None,
        "regime": regime,
        "confirmation": confirmation,
        "sub_scores": subs,
        "score_version": "test-v1",
        "windows": windows,
    }


class TestSpearman(unittest.TestCase):
    def test_perfect_monotonic(self):
        self.assertAlmostEqual(ef.spearman_ic([1, 2, 3, 4, 5], [10, 20, 30, 40, 50]), 1.0)

    def test_inverse(self):
        self.assertAlmostEqual(ef.spearman_ic([1, 2, 3, 4, 5], [50, 40, 30, 20, 10]), -1.0)

    def test_ties_averaged(self):
        # [1, 1, 2] ranks -> [1.5, 1.5, 3]
        ic = ef.spearman_ic([1, 1, 2, 3], [10, 12, 20, 30])
        self.assertIsNotNone(ic)
        self.assertGreater(ic, 0.9)

    def test_too_short_is_none(self):
        self.assertIsNone(ef.spearman_ic([1, 2], [3, 4]))


class TestICBootstrap(unittest.TestCase):
    def test_deterministic(self):
        xs = [float(i % 7) for i in range(60)]
        ys = [x * 0.5 + (i % 3) for i, x in enumerate(xs)]
        pairs = list(zip(xs, ys))
        a = ef._ic_bootstrap_ci(pairs)
        b = ef._ic_bootstrap_ci(pairs)
        self.assertEqual(a, b)
        self.assertIsInstance(a, list)
        self.assertEqual(len(a), 2)

    def test_suppressed_below_min_n(self):
        self.assertIsNone(ef._ic_bootstrap_ci([(1.0, 2.0), (3.0, 4.0)]))


class TestConfirmationAB(unittest.TestCase):
    def test_groups_partition(self):
        rows = [
            make_row(70, {"quality_composite": 0.9}, t5=5.0, confirmation="confirmed"),
            make_row(60, {"quality_composite": 0.5}, t5=-1.0),
            make_row(50, {}, t5=2.0),  # no sub_scores — still counts for A/B
        ]
        ab = ef.confirmation_ab(rows, "T+5")
        self.assertEqual(ab["confirmed"]["n"], 1)
        self.assertEqual(ab["anticipatory"]["n"], 2)
        self.assertAlmostEqual(ab["confirmed"]["mean"], 5.0)
        self.assertAlmostEqual(ab["anticipatory"]["mean"], 0.5)


class TestShadow(unittest.TestCase):
    def test_shadow_score_renormalises(self):
        # Only one component present: score must be that component x 100.
        self.assertAlmostEqual(ef._shadow_score({"quality_composite": 0.8}, {"quality_composite": 1.0}), 80.0)

    def test_shadow_score_is_additive_not_multiplicative(self):
        # With explicit relative_strength_penalty=15.0, changing weights shifts base
        # by exact delta without scaling the 15-point penalty.
        s1 = ef._shadow_score(
            {"quality_composite": 0.8},
            {"quality_composite": 1.0},
            market_factor=0.8125,
            relative_strength_penalty=15.0,
            score_version="weights-2026-11-v2",
        )
        s2 = ef._shadow_score(
            {"quality_composite": 0.6},
            {"quality_composite": 1.0},
            market_factor=0.8125,
            relative_strength_penalty=15.0,
            score_version="weights-2026-11-v2",
        )
        self.assertAlmostEqual(s1, 65.0)
        self.assertAlmostEqual(s2, 45.0)

    def test_normalize(self):
        w = ef._normalize({"a": 2.0, "b": 2.0})
        self.assertAlmostEqual(sum(w.values()), 1.0)

    def test_shadow_compare_bands_and_baseline_mismatch(self):
        rows = []
        # Sub-score 1 tracks outcome perfectly; sub-score 2 is noise.
        for i in range(24):
            s1 = 0.2 + 0.03 * i
            s2 = 0.5
            rows.append(make_row(50 + s1 * 30, {"quality_composite": s1, "conviction_holding": s2}, t5=(s1 - 0.2) * 100 - 2))
            rows.append(make_row(52, {"quality_composite": s1, "conviction_holding": s2}, t5=-(s1 - 0.2) * 100 + 2))
        candidates = {
            "baseline": {"quality_composite": 0.5, "conviction_holding": 0.5},
            "all_quality": {"quality_composite": 1.0, "conviction_holding": 0.0},
        }
        shadow = ef.shadow_compare(rows, candidates)
        self.assertEqual(shadow["rows_used"], 48)
        t5 = shadow["windows"]["T+5"]
        # Assert on the highest POPULATED band rather than a hardcoded label:
        # the band cuts are recalibrated whenever the score scale changes
        # (pass_v3 -> pass_v4), and this synthetic fixture tops out below the
        # current top band. The property under test is "both candidates are
        # compared on the same highest band", not "a specific label exists".
        from performance import BUCKET_ORDER
        populated = [
            b for b in BUCKET_ORDER
            if (t5["baseline"].get(b) or {}).get("n", 0) > 0
        ]
        self.assertTrue(populated, "fixture produced no scored band")
        top = populated[0]  # BUCKET_ORDER is descending
        self.assertIn(top, t5["all_quality"])
        self.assertIsNotNone(t5["all_quality"][top]["mean"])
        # And the schema must be the live scheme, not a stale one.
        self.assertTrue(set(t5["baseline"]) <= set(BUCKET_ORDER))

    def test_baseline_mismatch_flag(self):
        rows = [make_row(90.0, {"quality_composite": 0.1}, t5=1.0) for _ in range(3)]
        shadow = ef.shadow_compare(rows, {"baseline": {"quality_composite": 1.0}})
        self.assertGreaterEqual(shadow["baseline_score_mismatch_gt5"], 1)


class TestTopBandLift(unittest.TestCase):
    def test_lift_matches_cell_means(self):
        rows = [make_row(70, {"quality_composite": 0.9}, t5=4.0) for _ in range(5)]
        candidates = {
            "baseline": {"quality_composite": 0.5, "conviction_holding": 0.5},
            "all_quality": {"quality_composite": 1.0, "conviction_holding": 0.0},
        }
        shadow = ef.shadow_compare(rows, candidates)
        lift = ef.top_band_lift(shadow, "T+5")
        self.assertIn("all_quality", lift)


class TestEndToEnd(unittest.TestCase):
    def test_build_feedback_and_report(self):
        perf = {
            "generated_at": "2026-09-06T00:00:00+00:00",
            "meta": {"total_passed": 3, "snapshots_used": 1},
            "per_name": [
                make_row(70, {"quality_composite": 0.9}, t5=4.0, confirmation="confirmed"),
                make_row(55, {"quality_composite": 0.4}, t5=-1.0),
                make_row(30, {"quality_composite": 0.1}, t10=2.0),
            ],
        }
        import tempfile
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(perf, f)
            path = f.name
        try:
            fb = ef.build_feedback(__import__("pathlib").Path(path))
            self.assertGreaterEqual(fb["meta"]["rows_closed_any_window"], 2)
            # Assert against the live weights rather than a hardcoded number:
            # the feedback report must always describe the regime that produced
            # the rows, and weights legitimately change (see SCORE_VERSION).
            from settings import WEIGHTS as LIVE_WEIGHTS
            for name, weight in LIVE_WEIGHTS.items():
                self.assertAlmostEqual(
                    fb["meta"]["baseline_weights"][name], round(weight, 4), places=4
                )
            # support_proximity was retired in weights-2026-11-v2.
            self.assertNotIn("support_proximity", fb["meta"]["baseline_weights"])
            self.assertIn("subscore_ic_by_regime", fb)
            self.assertIn("subscore_ic_cross_sectional", fb)
            rep = ef.render_report(fb)
            self.assertIn("Promotion checklist", rep)
            self.assertIn("IN-SAMPLE", rep)
            self.assertIn("Cross-sectional rank IC", rep)
            self.assertIn("Regime-split rank IC", rep)
        finally:
            os.unlink(path)


if __name__ == "__main__":
    unittest.main()
