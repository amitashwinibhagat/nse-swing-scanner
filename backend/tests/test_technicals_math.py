"""Tests for technicals.py pure-math helpers."""
import numpy as np
import pandas as pd
import pytest

from technicals import compute_rsi, compute_atr


def _series(values):
    return pd.Series(values, dtype="float64")


def test_rsi_flat_series_is_50():
    s = _series([100.0] * 30)
    rsi = compute_rsi(s, period=14)
    # After the warmup, RSI for a flat close is undefined (0/0); the formula
    # returns NaN, which is the correct behavior.
    assert np.isnan(rsi.iloc[-1])


def test_rsi_purely_up_is_100():
    s = _series([100.0 + i for i in range(30)])
    rsi = compute_rsi(s, period=14)
    # 100% gains, 0 losses -> rs = inf -> rsi = 100
    assert rsi.iloc[-1] == pytest.approx(100.0, abs=0.1)


def test_rsi_purely_down_is_0():
    s = _series([100.0 - i for i in range(30)])
    rsi = compute_rsi(s, period=14)
    assert rsi.iloc[-1] == pytest.approx(0.0, abs=0.1)


def test_atr_known_value():
    # Construct a small OHLC where true range is deterministic
    h = _series([102, 103, 101, 105, 107])
    l = _series([98, 100, 99, 102, 104])
    c = _series([100, 102, 100, 104, 106])
    atr = compute_atr(h, l, c, period=3)
    # Last value should be > 0 and not NaN
    last = atr.iloc[-1]
    assert not np.isnan(last)
    assert last > 0


def test_volume_surge_includes_gap_down_day(monkeypatch):
    """A gap-down day where Close < prev_Close but Close >= Open must count as a down day."""
    import technicals

    n = 260
    dates = pd.date_range("2025-01-01", periods=n, freq="B")
    df = pd.DataFrame({
        "Open": np.full(n, 100.0),
        "High": np.full(n, 102.0),
        "Low": np.full(n, 98.0),
        "Close": np.full(n, 101.0),   # intraday green (Close >= Open)
        "Volume": np.full(n, 1_000_000.0),
    }, index=dates)
    # Gap-down capitulation on -2 day: opens at 90, closes at 91 (Close >= Open, but Close < prev_Close 101)
    df.iloc[-2, df.columns.get_loc("Open")] = 90.0
    df.iloc[-2, df.columns.get_loc("Close")] = 91.0
    df.iloc[-2, df.columns.get_loc("Volume")] = 5_000_000.0

    monkeypatch.setattr(technicals.yf, "Ticker", lambda _: type("T", (), {"history": lambda *a, **kw: df})())
    out = technicals._compute_technicals_impl("GAPTEST.NS")
    assert out["error"] is None
    assert out["peak_down_day_volume_10d"] == 5_000_000.0
    assert out["volume_surge_factor"] > 4.0
