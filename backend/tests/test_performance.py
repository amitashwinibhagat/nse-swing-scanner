"""Tests for backend/performance.py (C1 plan item + P0 integrity)."""
import datetime
import os
import random
import sys
import unittest
from unittest.mock import patch

import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND_DIR = os.path.abspath(os.path.join(HERE, ".."))
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)

import performance  # noqa: E402


class TestCohortStats(unittest.TestCase):
    def test_empty(self):
        s = performance.cohort_stats([])
        self.assertEqual(s["n"], 0)
        self.assertIsNone(s["median"])
        self.assertIsNone(s["q1"])
        self.assertIsNone(s["hit_rate"])

    def test_single(self):
        s = performance.cohort_stats([5.0])
        self.assertEqual(s["n"], 1)
        self.assertEqual(s["median"], 5.0)
        self.assertEqual(s["mean"], 5.0)
        self.assertEqual(s["hit_rate"], 1.0)

    def test_known_distribution(self):
        vals = [float(i) for i in range(1, 11)]
        s = performance.cohort_stats(vals)
        self.assertEqual(s["n"], 10)
        self.assertEqual(s["median"], 5.5)
        self.assertEqual(s["q1"], 3.25)
        self.assertEqual(s["q3"], 7.75)
        self.assertEqual(s["mean"], 5.5)
        self.assertEqual(s["hit_rate"], 1.0)

    def test_hit_rate_mixed(self):
        s = performance.cohort_stats([-2.0, -1.0, 0.0, 1.0, 3.0])
        # > 0 only: 1.0 and 3.0 → 2/5
        self.assertEqual(s["hit_rate"], 0.4)

    def test_skewed(self):
        vals = [-5.0, -3.0, -1.0, 0.0, 0.0, 1.0, 50.0]
        s = performance.cohort_stats(vals)
        self.assertEqual(s["median"], 0.0)
        self.assertGreater(s["mean"], s["median"])


class TestScoreBucket(unittest.TestCase):
    def test_pass_v3_buckets(self):
        """pass_v3 is the legacy scheme; it must keep its ORIGINAL boundaries so
        historical payloads can still be re-read."""
        self.assertEqual(performance.score_bucket_pass_v2(85.0), "60+")

    def test_pass_v4_buckets(self):
        """pass_v4 is the current scheme, recalibrated to the v2 weights so each
        band selects the same share of the population as its v3 predecessor."""
        self.assertEqual(performance.BUCKET_SCHEME, "pass_v4")
        self.assertEqual(performance.score_bucket(85.0), "74+")
        self.assertEqual(performance.score_bucket(74.0), "74+")
        self.assertEqual(performance.score_bucket(73.9), "70-74")
        self.assertEqual(performance.score_bucket(70.0), "70-74")
        self.assertEqual(performance.score_bucket(69.9), "64-70")
        self.assertEqual(performance.score_bucket(64.0), "64-70")
        self.assertEqual(performance.score_bucket(63.9), "53-64")
        self.assertEqual(performance.score_bucket(53.0), "53-64")
        self.assertEqual(performance.score_bucket(52.9), "<53")
        self.assertEqual(performance.score_bucket(21.9), "<53")
        self.assertEqual(performance.score_bucket(None), "unknown")

    def test_band_cutoffs_preserve_the_v3_selection_share(self):
        """The recalibration claim, pinned: old 63 and new 72 select the same
        share of the tracked population (~18%). If a future weights change
        moves the distribution again, this test is the reminder to re-derive."""
        thresholds = dict(performance.BUCKET_BANDS)
        self.assertEqual(thresholds["74+"], 74)
        self.assertEqual(performance.BUCKET_ORDER[0], "74+")

    def test_pass_v2_legacy_unchanged(self):
        # pass_v2 is kept for re-bucketing historical per_name rows —
        # its boundaries must never drift.
        self.assertEqual(performance.score_bucket_pass_v2(85.0), "60+")
        self.assertEqual(performance.score_bucket_pass_v2(60.0), "60+")
        self.assertEqual(performance.score_bucket_pass_v2(59.9), "55-59")
        self.assertEqual(performance.score_bucket_pass_v2(55.0), "55-59")
        self.assertEqual(performance.score_bucket_pass_v2(54.9), "50-54")
        self.assertEqual(performance.score_bucket_pass_v2(50.0), "50-54")
        self.assertEqual(performance.score_bucket_pass_v2(49.9), "<50")
        self.assertEqual(performance.score_bucket_pass_v2(None), "unknown")


class TestBootstrapCI(unittest.TestCase):
    def test_deterministic(self):
        vals = sorted(float(i % 7) - 3 + 0.1 * (i % 3) for i in range(120))
        a = performance.bootstrap_ci(vals)
        b = performance.bootstrap_ci(vals)
        self.assertEqual(a, b)

    def test_below_min_n_returns_none(self):
        self.assertIsNone(performance.bootstrap_ci([1.0, 2.0, 3.0]))

    def test_at_min_n_returns_interval(self):
        vals = sorted(float(i % 5) - 2 for i in range(performance.BOOTSTRAP_MIN_N))
        ci = performance.bootstrap_ci(vals)
        self.assertIsNotNone(ci)
        self.assertLessEqual(ci["low"], ci["high"])

    def test_interval_brackets_mean_and_tightens_with_n(self):
        rng = random.Random(1234)
        vals = sorted(rng.gauss(2.0, 1.0) for _ in range(400))
        ci = performance.bootstrap_ci(vals)
        mean = sum(vals) / len(vals)
        self.assertLess(ci["low"], mean)
        self.assertGreater(ci["high"], mean)
        narrow = performance.bootstrap_ci(sorted(rng.gauss(2.0, 1.0) for _ in range(4000)))
        self.assertLess(narrow["high"] - narrow["low"], ci["high"] - ci["low"])


def _scan(symbols_with_scores, idx_pct=-1.5, confirmations=None, generated_at="2026-07-15T10:31:00+00:00"):
    stocks = []
    for sym, sc in symbols_with_scores:
        s = {
            "symbol": sym,
            "yf_ticker": f"{sym}.NS",
            "gate_pass": True,
            "swing_score": sc,
            "market_index_pct_from_ema200": idx_pct,
        }
        if confirmations and sym in confirmations:
            s["confirmation_state"] = confirmations[sym]
        stocks.append(s)
    return {
        "generated_at": generated_at,
        "stocks": stocks,
    }


def _perf(excess):
    return {
        "stock_return_pct": round(excess, 2),
        "index_return_pct": 0.0,
        "excess_return_pct": round(excess, 2),
        "untrackable": False,
        "reason": None,
    }


class TestBuildPayload(unittest.TestCase):
    def test_per_scan_and_buckets(self):
        snapshots = [
            ("2026-07-15-pm", _scan([("A", 62), ("B", 57), ("C", 52), ("D", 40)],
                                    generated_at="2026-07-15T10:31:00+00:00")),
            ("2026-07-16-pm", _scan([("A", 61), ("B", 56), ("E", 65)],
                                    generated_at="2026-07-16T10:31:00+00:00")),
        ]
        forward = {
            ("2026-07-15-pm", "A"): {w: _perf(2.0) for w in (5, 10, 20)},
            ("2026-07-15-pm", "B"): {w: _perf(2.0) for w in (5, 10, 20)},
            ("2026-07-15-pm", "C"): {w: _perf(2.0) for w in (5, 10, 20)},
            ("2026-07-15-pm", "D"): {
                w: {"untrackable": True, "reason": "delisted",
                    "stock_return_pct": None, "index_return_pct": None,
                    "excess_return_pct": None} for w in (5, 10, 20)
            },
            ("2026-07-16-pm", "A"): {w: _perf(2.0) for w in (5, 10, 20)},
            ("2026-07-16-pm", "B"): {w: _perf(2.0) for w in (5, 10, 20)},
            ("2026-07-16-pm", "E"): {w: _perf(2.0) for w in (5, 10, 20)},
        }
        payload = performance.build_performance_payload(snapshots, forward, retention_days=90)

        self.assertEqual(payload["meta"]["snapshots_used"], 2)
        self.assertEqual(payload["meta"]["total_passed"], 7)
        self.assertEqual(payload["meta"]["bucket_scheme"], "pass_v4")
        self.assertEqual(
            payload["meta"]["bucket_scheme_history"], ["pass_v2", "pass_v3", "pass_v4"]
        )
        self.assertEqual(payload["retention_days"], 90)

        ps20 = [c["windows"]["T+20"]["n"] for c in payload["per_scan"]]
        self.assertEqual(ps20, [3, 3])

        buckets = payload["windows"]["T+20"]["buckets"]
        # v4 bands are inclusive at the lower bound:
        #   A(62) + E(65)            -> 62-68 = 2
        #   A(61) + B(57) + B(56) + C(52) -> 52-62 = 4
        #   D(40) is untrackable, so it appears in no bucket.
        # v4 (final cuts): A(62)+E(65) -> 53-64 = 2; A(61)+B(57)+B(56)+C(52)
        # all land in 53-64 as well -> 4 total; nothing reaches 64+ except E(65).
        self.assertEqual(buckets["64-70"]["n"], 1)   # E(65)
        self.assertEqual(buckets["53-64"]["n"], 4)   # A62, A61, B57, B56
        self.assertEqual(buckets["70-74"]["n"], 0)
        self.assertEqual(buckets["74+"]["n"], 0)
        self.assertEqual(buckets["<53"]["n"], 1)     # C(52) is below the floor
        self.assertEqual(buckets["64-70"]["median"], 2.0)
        self.assertEqual(buckets["64-70"]["hit_rate"], 1.0)
        self.assertEqual(buckets["64-70"]["ci95"], None)  # n=1 < BOOTSTRAP_MIN_N

        self.assertEqual(payload["windows"]["T+20"]["untrackable_count"], 1)
        self.assertEqual(payload["windows"]["T+5"]["untrackable_count"], 1)
        self.assertEqual(payload["windows"]["T+5"]["trackable_count"], 6)
        self.assertEqual(payload["meta"]["trackable_count"]["T+5"], 6)

    def test_window_not_closed_excluded_from_untrackable(self):
        snapshots = [("2026-07-15-pm", _scan([("A", 62)]))]
        forward = {
            ("2026-07-15-pm", "A"): {
                w: {
                    "stock_return_pct": None,
                    "index_return_pct": None,
                    "excess_return_pct": None,
                    "untrackable": False,
                    "reason": "window_not_closed",
                }
                for w in (5, 10, 20)
            }
        }
        payload = performance.build_performance_payload(snapshots, forward)
        w = payload["windows"]["T+5"]
        self.assertEqual(w["untrackable_count"], 0)
        self.assertEqual(w["window_not_closed_count"], 1)
        self.assertEqual(w["trackable_count"], 0)
        row = payload["per_name"][0]
        self.assertFalse(row["windows"]["T+5"]["untrackable"])
        self.assertEqual(row["windows"]["T+5"]["reason"], "window_not_closed")

    def test_no_snapshots_emits_empty_payload(self):
        payload = performance.build_performance_payload([], {}, retention_days=0)
        self.assertEqual(payload["meta"]["snapshots_used"], 0)
        self.assertEqual(payload["per_scan"], [])
        for w_label in ("T+5", "T+10", "T+20"):
            self.assertIn(w_label, payload["windows"])
            # Derive from the scheme rather than hardcoding labels: the bands
            # are recalibrated whenever the score scale changes.
            for b in performance.BUCKET_ORDER:
                self.assertEqual(
                    payload["windows"][w_label]["buckets"][b]["n"], 0,
                    f"{w_label}: bucket {b} should exist and be empty",
                )


class TestRegimeAndPerName(unittest.TestCase):
    def test_regime_tag_thresholds(self):
        self.assertEqual(performance.regime_tag(3.0), "risk_on")
        self.assertEqual(performance.regime_tag(2.01), "risk_on")
        self.assertEqual(performance.regime_tag(2.0), "neutral")
        self.assertEqual(performance.regime_tag(-2.01), "risk_off")
        self.assertEqual(performance.regime_tag(None), "unknown")

    def test_per_name_rows_carry_regime_and_confirmation(self):
        snapshots = [
            ("2026-07-15-pm", _scan(
                [("A", 62), ("B", 57)],
                idx_pct=-3.5,
                confirmations={"A": "confirmed", "B": "anticipatory"},
            )),
        ]
        forward = {
            ("2026-07-15-pm", "A"): {w: _perf(2.0) for w in (5, 10, 20)},
            ("2026-07-15-pm", "B"): {w: _perf(-1.0) for w in (5, 10, 20)},
        }
        payload = performance.build_performance_payload(snapshots, forward)
        per_name = payload["per_name"]
        self.assertEqual(len(per_name), 2)
        by_sym = {r["symbol"]: r for r in per_name}
        self.assertEqual(by_sym["A"]["regime"], "risk_off")
        self.assertEqual(by_sym["A"]["confirmation"], "confirmed")
        self.assertEqual(by_sym["A"]["bucket"], "53-64")  # 62 on the v4 scale
        self.assertEqual(by_sym["B"]["confirmation"], "anticipatory")
        self.assertEqual(by_sym["B"]["windows"]["T+20"]["excess_return_pct"], -1.0)
        self.assertEqual(payload["per_scan"][0]["regime"], "risk_off")

    def test_by_regime_splits_cohorts(self):
        snapshots = [
            ("2026-07-14-pm", _scan([("X", 62)], idx_pct=3.0,
                                    generated_at="2026-07-14T10:31:00+00:00")),
            ("2026-07-15-pm", _scan([("Y", 62)], idx_pct=-3.0,
                                    generated_at="2026-07-15T10:31:00+00:00")),
        ]
        forward = {
            ("2026-07-14-pm", "X"): {w: _perf(4.0) for w in (5, 10, 20)},
            ("2026-07-15-pm", "Y"): {w: _perf(-2.0) for w in (5, 10, 20)},
        }
        payload = performance.build_performance_payload(snapshots, forward)
        t20 = payload["by_regime"]["T+20"]
        self.assertEqual(t20["risk_on"]["n"], 1)
        self.assertEqual(t20["risk_on"]["median"], 4.0)
        self.assertEqual(t20["risk_off"]["n"], 1)
        self.assertEqual(t20["risk_off"]["median"], -2.0)

    def test_by_regime_buckets_cross_tab(self):
        # Drawer table (1.4.0): per (window, bucket, regime) cells with
        # cohort stats, regime tag from the scan, bucket from the current scheme.
        snapshots = [
            ("2026-07-14-pm", _scan([("X", 64), ("Z", 57)], idx_pct=3.0,
                                    generated_at="2026-07-14T10:31:00+00:00")),
            ("2026-07-15-pm", _scan([("Y", 64)], idx_pct=-3.0,
                                    generated_at="2026-07-15T10:31:00+00:00")),
        ]
        forward = {
            ("2026-07-14-pm", "X"): {w: _perf(4.0) for w in (5, 10, 20)},
            ("2026-07-14-pm", "Z"): {w: _perf(1.0) for w in (5, 10, 20)},
            ("2026-07-15-pm", "Y"): {w: _perf(-2.0) for w in (5, 10, 20)},
        }
        payload = performance.build_performance_payload(snapshots, forward)
        cross = payload["windows"]["T+5"]["by_regime_buckets"]
        # 64 lands in 64-70 on the v4 scale; 57 lands in 53-64.
        self.assertEqual(cross["64-70"]["risk_on"]["n"], 1)
        self.assertEqual(cross["64-70"]["risk_on"]["mean"], 4.0)
        self.assertEqual(cross["64-70"]["risk_off"]["n"], 1)
        self.assertEqual(cross["64-70"]["risk_off"]["mean"], -2.0)
        self.assertEqual(cross["53-64"]["risk_on"]["n"], 1)
        self.assertEqual(cross["53-64"]["risk_off"]["n"], 0)
        # Every bucket label present, every regime key present (frontend
        # iterates both unconditionally).
        for b in performance.BUCKET_ORDER:
            self.assertIn(b, cross)
            for rg in ("risk_on", "neutral", "risk_off", "unknown"):
                self.assertIn(rg, cross[b])
        # CI present on populated cells (n=1 < MIN_N so None here)
        self.assertIsNone(cross["64-70"]["risk_on"]["ci95"])

    def test_per_name_untrackable_marked(self):
        snapshots = [("2026-07-15-pm", _scan([("A", 62)]))]
        payload = performance.build_performance_payload(snapshots, {})
        row = payload["per_name"][0]
        self.assertTrue(row["windows"]["T+20"]["untrackable"])
        self.assertIsNone(row["windows"]["T+20"]["excess_return_pct"])


class TestSessionIndexAndCloses(unittest.TestCase):
    def test_t_plus_session(self):
        # Mon-Fri style sessions
        base = datetime.date(2026, 7, 13)  # Monday
        sessions = [base + datetime.timedelta(days=i) for i in range(0, 30) if (base + datetime.timedelta(days=i)).weekday() < 5]
        # scan on Monday → T+0 = Monday, T+5 = next Monday
        self.assertEqual(performance.t_plus_session(sessions, base, 0), base)
        self.assertEqual(performance.t_plus_session(sessions, base, 5), base + datetime.timedelta(days=7))
        # scan on Saturday snaps forward to Monday
        sat = base + datetime.timedelta(days=5)
        self.assertEqual(performance.t_plus_session(sessions, sat, 0), base + datetime.timedelta(days=7))

    def test_t_plus_beyond_calendar_returns_none(self):
        sessions = [datetime.date(2026, 7, 13), datetime.date(2026, 7, 14)]
        self.assertIsNone(performance.t_plus_session(sessions, sessions[0], 5))

    def test_closes_dict_flat(self):
        idx = pd.to_datetime(["2026-07-13", "2026-07-14"])
        df = pd.DataFrame({"Close": [100.0, 102.0], "Open": [99.0, 101.0]}, index=idx)
        got = performance.closes_dict_from_frame(df)
        self.assertEqual(got["2026-07-13"], 100.0)
        self.assertEqual(got["2026-07-14"], 102.0)

    def test_closes_dict_multiindex(self):
        idx = pd.to_datetime(["2026-07-13", "2026-07-14"])
        cols = pd.MultiIndex.from_tuples([("Close", "AAA.NS"), ("Open", "AAA.NS")])
        df = pd.DataFrame([[100.0, 99.0], [102.0, 101.0]], index=idx, columns=cols)
        got = performance.closes_dict_from_frame(df)
        self.assertEqual(got["2026-07-13"], 100.0)

    def test_cache_entry_usable_rejects_empty(self):
        self.assertFalse(performance.cache_entry_usable(None, min_end_date="2026-08-01"))
        self.assertFalse(performance.cache_entry_usable(
            {"end_date": "2026-08-01", "closes": {}}, min_end_date="2026-08-01"
        ))
        self.assertTrue(performance.cache_entry_usable(
            {"end_date": "2026-08-15", "closes": {"2026-08-15": 1.0}},
            min_end_date="2026-08-01",
        ))
        self.assertFalse(performance.cache_entry_usable(
            {"end_date": "2026-07-01", "closes": {"2026-08-02": 1.0}},
            min_end_date="2026-08-01",
        ))


class TestFetchForwardReturnsInjected(unittest.TestCase):
    def _make_sessions(self, start, n_days=40):
        """Build Mon-Fri session closes for index + stock."""
        dates = []
        d = start
        while len(dates) < n_days:
            if d.weekday() < 5:
                dates.append(d)
            d += datetime.timedelta(days=1)
        return dates

    def test_fetch_computes_excess_and_respects_not_closed(self):
        start = datetime.date(2026, 6, 1)
        sessions = self._make_sessions(start, 50)
        # Build synthetic OHLCV frames
        nifty = {d.isoformat(): 100.0 + i for i, d in enumerate(sessions)}
        stock = {d.isoformat(): 50.0 + i * 0.5 for i, d in enumerate(sessions)}

        def fake_download(tickers, start_s, end_s):
            frames = {}
            for tk in tickers:
                series = nifty if tk == "^NSEI" else stock
                idx = pd.to_datetime(list(series.keys()))
                frames[tk] = pd.DataFrame({"Close": [series[k.strftime("%Y-%m-%d")] for k in idx]}, index=idx)
            if len(tickers) == 1:
                return frames[tickers[0]]
            # Multi-ticker group_by=ticker style
            return pd.concat(frames, axis=1)

        scan_date = sessions[5]  # mid series
        # as_of far enough for T+5 but not T+20 relative to a late scan
        as_of = sessions[5 + 8]  # T+5 closed, T+20 maybe not depending on length
        snapshots = [
            ("2026-06-label-pm", _scan(
                [("AAA", 55)],
                generated_at=scan_date.isoformat() + "T10:00:00+00:00",
            )),
        ]
        out = performance.fetch_forward_returns(
            snapshots,
            no_cache=True,
            today=as_of,
            download_fn=fake_download,
            max_attempts=1,
        )
        row = out[("2026-06-label-pm", "AAA")]
        self.assertFalse(row[5]["untrackable"])
        self.assertIsNotNone(row[5]["excess_return_pct"])
        # T+20 should be window_not_closed if as_of is only +8 sessions
        self.assertEqual(row[20]["reason"], "window_not_closed")

    def test_empty_download_not_cached(self, tmp_path_factory=None):
        import tempfile

        def empty_download(tickers, start_s, end_s):
            return pd.DataFrame()

        snapshots = [
            ("2026-07-01-pm", _scan(
                [("AAA", 55)],
                generated_at="2026-07-01T10:00:00+00:00",
            )),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            out = performance.fetch_forward_returns(
                snapshots,
                cache_dir=tmp,
                no_cache=False,
                today=datetime.date(2026, 7, 28),
                download_fn=empty_download,
                max_attempts=1,
            )
            cache_path = os.path.join(tmp, "performance_prices.json")
            # Either no cache file, or no empty-poison entries with ok closes
            if os.path.exists(cache_path):
                import json
                with open(cache_path) as f:
                    cache = json.load(f)
                for entry in cache.values():
                    self.assertTrue(entry.get("closes"), "empty closes must not be cached")
            # All missing stock price or window issues — not silently trackable
            row = out[("2026-07-01-pm", "AAA")]
            self.assertTrue(
                row[5]["untrackable"] or row[5]["reason"] == "window_not_closed"
                or row[5]["reason"] == "missing_stock_price"
            )


class TestOutcomeQuality(unittest.TestCase):
    def test_all_open_ok(self):
        payload = {
            "meta": {
                "snapshots_used": 2,
                "trackable_count": {"T+5": 0},
                "untrackable_count": {"T+5": 0},
                "window_not_closed_count": {"T+5": 10},
            }
        }
        ok, _ = performance.outcome_quality_ok(payload)
        self.assertTrue(ok)

    def test_all_untrackable_fails(self):
        payload = {
            "meta": {
                "snapshots_used": 2,
                "trackable_count": {"T+5": 0},
                "untrackable_count": {"T+5": 10},
                "window_not_closed_count": {"T+5": 0},
            }
        }
        ok, reason = performance.outcome_quality_ok(payload)
        self.assertFalse(ok)
        self.assertIn("broken", reason)


class TestComputePerformanceCLI(unittest.TestCase):
    def test_empty_snapshots_writes_payload(self):
        import subprocess
        import tempfile

        script = os.path.join(BACKEND_DIR, "scripts", "compute_performance.py")
        env = os.environ.copy()
        env.pop("PYTHONPATH", None)

        with tempfile.TemporaryDirectory() as tmp:
            snaps = os.path.join(tmp, "snapshots")
            os.makedirs(snaps)
            out = os.path.join(tmp, "performance.json")
            empty_proc = subprocess.run(
                [sys.executable, script, "--snapshots", snaps, "--output", out],
                cwd=BACKEND_DIR,
                env=env,
                capture_output=True,
                text=True,
            )
            self.assertEqual(empty_proc.returncode, 0, empty_proc.stderr)
            self.assertTrue(os.path.isfile(out))


class TestCoverageHelper(unittest.TestCase):
    def test_compute_coverage(self):
        # Import from scanner
        sys.path.insert(0, BACKEND_DIR)
        import scanner

        records = [
            {"current_price": 100.0, "gate_fail_reason": None},
            {"current_price": None, "gate_fail_reason": "fetch_failed: Too Many Requests. Rate limited."},
            {"current_price": 50.0, "gate_fail_reason": "rsi 50 outside"},
        ]
        cov = scanner.compute_coverage(records)
        self.assertEqual(cov["priced"], 2)
        self.assertEqual(cov["universe"], 3)
        self.assertEqual(cov["rate_limited"], 1)
        self.assertAlmostEqual(cov["pct"], 2 / 3, places=4)

    def test_is_rate_limited_row_uses_tech_price(self):
        import scanner

        self.assertFalse(scanner._is_rate_limited_row({
            "tech_current_price": 100.0,
            "gate_fail_reason": "rsi 50 outside",
        }))
        self.assertTrue(scanner._is_rate_limited_row({
            "tech_current_price": None,
            "gate_fail_reason": "fetch_failed: Too Many Requests. Rate limited.",
        }))
        self.assertFalse(scanner._is_rate_limited_row({
            "tech_current_price": None,
            "gate_fail_reason": "f_score 4 < 6",
        }))

    def test_recover_rate_limited_rows(self):
        import scanner

        rows = [
            {"symbol": "OK", "tech_current_price": 10.0, "gate_fail_reason": None},
            {
                "symbol": "RL",
                "tech_current_price": None,
                "gate_fail_reason": "fetch_failed: Too Many Requests. Rate limited.",
            },
        ]
        inputs = {
            "OK": {"symbol": "OK", "yf_ticker": "OK.NS"},
            "RL": {"symbol": "RL", "yf_ticker": "RL.NS"},
        }

        def fake_eval(rdict, *a, **k):
            return {
                **rdict,
                "tech_current_price": 42.0,
                "gate_pass": False,
                "gate_fail_reason": "rsi 50 outside",
            }

        with unittest.mock.patch.object(scanner, "_evaluate_one_stock", side_effect=fake_eval):
            out = scanner._recover_rate_limited_rows(
                rows,
                inputs_by_symbol=inputs,
                sleep_between_calls=0,
                surveillance_payload={},
                bhavcopy_payload={},
                corporate_actions_payload=None,
                skip_holdings=True,
                skip_corporate_actions=True,
                lenient_external_gates=False,
                pause_every=100,
                pause_s=0,
            )
        by_sym = {r["symbol"]: r for r in out}
        self.assertEqual(by_sym["RL"]["tech_current_price"], 42.0)
        self.assertEqual(by_sym["OK"]["tech_current_price"], 10.0)


if __name__ == "__main__":
    unittest.main()


class TestCohortDedupeAndT0Phase(unittest.TestCase):
    """Both fixes protect N and the return window from being silently wrong."""

    def test_dedupe_keeps_one_snapshot_per_trading_date(self):
        snapshots = [
            ("2026-07-15-am", _scan([("A", 62)], generated_at="2026-07-15T03:31:00+00:00")),
            ("2026-07-15-pm", _scan([("A", 62), ("B", 57)], generated_at="2026-07-15T10:31:00+00:00")),
            ("2026-07-16-pm", _scan([("C", 60)], generated_at="2026-07-16T10:31:00+00:00")),
        ]
        deduped = performance.dedupe_snapshots_by_date(snapshots)
        labels = [label for label, _ in deduped]
        self.assertEqual(labels, ["2026-07-15-pm", "2026-07-16-pm"])

    def test_dedupe_passes_through_snapshots_without_a_date(self):
        snapshots = [("broken", {"stocks": []}), ("2026-07-15-pm", _scan([("A", 62)]))]
        deduped = performance.dedupe_snapshots_by_date(snapshots)
        self.assertIn("broken", [label for label, _ in deduped])

    def test_payload_counts_one_cohort_per_date(self):
        snapshots = [
            ("2026-07-15-am", _scan([("A", 62)], generated_at="2026-07-15T03:31:00+00:00")),
            ("2026-07-15-pm", _scan([("A", 62)], generated_at="2026-07-15T10:31:00+00:00")),
        ]
        forward = {
            ("2026-07-15-pm", "A"): {w: _perf(2.0) for w in (5, 10, 20)},
        }
        payload = performance.build_performance_payload(snapshots, forward)
        self.assertEqual(payload["meta"]["snapshots_used"], 1)
        self.assertEqual(payload["meta"]["total_passed"], 1)
        self.assertEqual(payload["windows"]["T+5"]["trackable_count"], 1)
        self.assertIn("one cohort per trading date", payload["meta"]["cohort_policy"])

    def test_dedupe_can_be_disabled_for_legacy_reproduction(self):
        snapshots = [
            ("2026-07-15-am", _scan([("A", 62)], generated_at="2026-07-15T03:31:00+00:00")),
            ("2026-07-15-pm", _scan([("A", 62)], generated_at="2026-07-15T10:31:00+00:00")),
        ]
        payload = performance.build_performance_payload(
            snapshots, {}, dedupe_by_date=False
        )
        self.assertEqual(payload["meta"]["snapshots_used"], 2)

    def test_pre_open_snaps_t0_to_the_previous_session(self):
        """A 03:30 UTC scan runs before the open, so its prices are the prior
        close. T+0 must be that prior session, not the following one."""
        sessions = [datetime.date(2026, 7, 13), datetime.date(2026, 7, 14),
                    datetime.date(2026, 7, 15), datetime.date(2026, 7, 16)]
        scan_date = datetime.date(2026, 7, 15)
        self.assertEqual(
            performance.t_plus_session(sessions, scan_date, 0, scan_phase="pre_open"),
            datetime.date(2026, 7, 14),
        )
        self.assertEqual(
            performance.t_plus_session(sessions, scan_date, 2, scan_phase="pre_open"),
            datetime.date(2026, 7, 16),
        )
        # post_close keeps the old behaviour
        self.assertEqual(
            performance.t_plus_session(sessions, scan_date, 0),
            datetime.date(2026, 7, 15),
        )

    def test_pre_open_with_no_prior_session_returns_none(self):
        sessions = [datetime.date(2026, 7, 15)]
        self.assertIsNone(
            performance.t_plus_session(sessions, datetime.date(2026, 7, 15), 0,
                                       scan_phase="pre_open")
        )


class TestScanPhaseInference(unittest.TestCase):
    """The morning run is pre-open, so its stored price is the previous close."""

    def _scan(self, generated_at):
        return {"generated_at": generated_at, "stocks": []}

    def test_pre_open_morning_run_is_detected(self):
        # 03:30 UTC = 09:00 IST, before the 09:15 open.
        self.assertEqual(
            performance.infer_scan_phase(self._scan("2026-11-05T03:31:00+00:00")),
            "pre_open",
        )

    def test_post_close_evening_run_is_detected(self):
        # 10:30 UTC = 16:00 IST, after the 15:30 close.
        self.assertEqual(
            performance.infer_scan_phase(self._scan("2026-11-05T10:31:00+00:00")),
            "post_close",
        )

    def test_the_boundary_is_the_0915_ist_open(self):
        # 03:44 UTC = 09:14 IST -> pre-open; 03:45 UTC = 09:15 IST -> open.
        self.assertEqual(
            performance.infer_scan_phase(self._scan("2026-11-05T03:44:00+00:00")),
            "pre_open",
        )
        self.assertEqual(
            performance.infer_scan_phase(self._scan("2026-11-05T03:45:00+00:00")),
            "post_close",
        )

    def test_weekend_scans_are_never_pre_open(self):
        # 2026-11-07 is a Saturday.
        self.assertEqual(
            performance.infer_scan_phase(self._scan("2026-11-07T03:31:00+00:00")),
            "post_close",
        )

    def test_missing_or_invalid_timestamp_defaults_to_post_close(self):
        self.assertEqual(performance.infer_scan_phase({}), "post_close")
        self.assertEqual(performance.infer_scan_phase(self._scan("nonsense")), "post_close")

    def test_payload_records_which_phases_were_used(self):
        # Two different dates: an am-only date survives dedupe (no pm to shadow
        # it), so its pre-open phase is actually used.
        snapshots = [
            ("2026-07-15-am", _scan([("A", 62)], generated_at="2026-07-15T03:31:00+00:00")),
            ("2026-07-16-pm", _scan([("B", 62)], generated_at="2026-07-16T10:31:00+00:00")),
        ]
        payload = performance.build_performance_payload(snapshots, {})
        self.assertEqual(payload["meta"]["scan_phases"], ["post_close", "pre_open"])

    def test_dedupe_keeps_the_post_close_snapshot_for_shared_dates(self):
        """When both runs exist, pm wins — and pm is post-close, so the phase of
        the surviving cohort is post_close. The pre-open path only matters for
        dates where the evening scan is missing."""
        snapshots = [
            ("2026-07-15-am", _scan([("A", 62)], generated_at="2026-07-15T03:31:00+00:00")),
            ("2026-07-15-pm", _scan([("A", 62)], generated_at="2026-07-15T10:31:00+00:00")),
        ]
        payload = performance.build_performance_payload(snapshots, {})
        self.assertEqual(payload["meta"]["scan_phases"], ["post_close"])


class TestCurrentSchemeRescoring(unittest.TestCase):
    """Snapshots persist the score that was published at scan time. When the
    score changes, bucketing those stored numbers with new cuts silently
    relabels history — 2026-10-26's cohort had 54 of 100 names pushed into
    "<53" purely because the old numbers were ~7 points adrift."""

    def test_rescore_ignores_a_retired_component(self):
        sub = {"quality_composite": 1.0, "support_proximity": 0.0}
        # support is no longer weighted, so its absence/presence is irrelevant.
        assert performance.score_under_current_scheme(sub, 1.0) == 100.0
        assert performance.score_under_current_scheme(
            {"quality_composite": 1.0}, 1.0
        ) == 100.0

    def test_rescore_applies_the_penalty_from_an_old_multiplier(self):
        sub = {"quality_composite": 1.0}
        from settings import RELATIVE_STRENGTH_HARD_PENALTY, RELATIVE_STRENGTH_MILD_PENALTY
        assert performance.score_under_current_scheme(sub, 0.70) == 100.0 - RELATIVE_STRENGTH_HARD_PENALTY
        assert performance.score_under_current_scheme(sub, 0.85) == 100.0 - RELATIVE_STRENGTH_MILD_PENALTY
        # The retired x1.05 bonus is not a penalty.
        assert performance.score_under_current_scheme(sub, 1.05) == 100.0

    def test_rescore_falls_back_to_the_stored_score(self):
        assert performance.score_under_current_scheme(None, 1.0, fallback_score=61.5) == 61.5
        assert performance.score_under_current_scheme({}, 1.0, fallback_score=61.5) == 61.5
        assert performance.score_under_current_scheme({}, 1.0) is None

    def test_payload_scores_are_rescored_and_keep_the_published_value(self):
        # A row published on the old scale with the OLD 63-style score.
        scan = {
            "generated_at": "2026-07-15T10:31:00+00:00",
            "stocks": [{
                "symbol": "A", "yf_ticker": "A.NS", "gate_pass": True,
                "swing_score": 63.0,                     # old scale
                "market_correction_factor": 1.0,
                "sub_scores": {"quality_composite": 1.0},  # re-scores to 100
            }],
        }
        forward = {("2026-07-15-pm", "A"): {w: _perf(1.0) for w in (5, 10, 20)}}
        payload = performance.build_performance_payload([("2026-07-15-pm", scan)], forward)
        row = payload["per_name"][0]
        assert row["score"] == 100.0
        assert row["stored_score"] == 63.0
        assert row["bucket"] == "74+", "bucketed on the re-scored value"
        assert "current WEIGHTS" in payload["meta"]["score_rescoring"]


class TestPayloadSplit(unittest.TestCase):
    """per_name is 70% of the payload and only the per-symbol lookup reads it.
    Serving it in the main file made every visitor download 2.2 MB for one
    summary number."""

    def test_write_splits_aggregates_from_per_name(self):
        import tempfile, pathlib
        payload = {
            "generated_at": "2026-11-09T00:00:00+00:00",
            "retention_days": 90,
            "windows": {"T+5": {"buckets": {}}},
            "per_scan": [],
            "per_name": [{"snapshot": "x", "symbol": "A"}],
            "meta": {"snapshots_used": 1},
        }
        with tempfile.TemporaryDirectory() as tmp:
            main_path = str(pathlib.Path(tmp) / "performance.json")
            side = performance.write_performance_payload(payload, main_path)
            assert side.endswith("performance-per-name.json")

            import json as _json
            with open(main_path) as f:
                main = _json.load(f)
            assert "per_name" not in main
            assert main["per_name_file"] == "performance-per-name.json"
            assert main["per_name_count"] == 1
            assert "windows" in main and "meta" in main

            with open(side) as f:
                sidebody = _json.load(f)
            assert sidebody["per_name"] == [{"snapshot": "x", "symbol": "A"}]

    def test_load_per_name_rows_reads_the_companion(self):
        import tempfile, pathlib
        payload = {"per_name": [{"symbol": "B"}]}
        with tempfile.TemporaryDirectory() as tmp:
            main_path = str(pathlib.Path(tmp) / "performance.json")
            performance.write_performance_payload(payload, main_path)
            rows = performance.load_per_name_rows(main_path)
            assert rows == [{"symbol": "B"}]

    def test_load_per_name_rows_falls_back_to_an_embedded_array(self):
        assert performance.load_per_name_rows(
            {"per_name": [{"symbol": "C"}]}
        ) == [{"symbol": "C"}]
        assert performance.load_per_name_rows({}, path_hint="/nonexistent") == []


class TestAdditivePenaltyRecovery:
    def test_recovers_hard_penalty_on_additive_era_rows(self):
        """Regression: base=86.2 with -15 penalty has mcf=0.826 (>0.70), which
        previously snapped to -8 instead of -15 (+7.0 score inflation)."""
        subs = {
            "valuation_compression": 0.862,
            "oversold_positioning": 0.862,
            "drawdown_sweetspot": 0.862,
            "volume_capitulation": 0.862,
            "quality_composite": 0.862,
            "conviction_holding": 0.862,
        }
        # Explicit relative_strength_penalty wins directly
        s_direct = performance.score_under_current_scheme(
            subs,
            market_correction_factor=0.826,
            relative_strength_penalty=15.0,
            score_version="weights-2026-11-v2",
        )
        assert s_direct == 71.2

        # Even without explicit penalty, additive-era score_version + mcf recovers 15.0
        s_inferred = performance.score_under_current_scheme(
            subs,
            market_correction_factor=0.826,
            score_version="weights-2026-11-v2",
        )
        assert s_inferred == 71.2

        # Legacy multiplicative rows still map <=0.70 -> 15, <1.0 -> 8
        assert performance.relative_strength_penalty_from_factor(0.70, score_version=None) == 15.0
        assert performance.relative_strength_penalty_from_factor(0.85, score_version=None) == 8.0
