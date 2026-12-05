"""Tests for the Dec-2026 review fixes."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mtfscan.backtest import simulate  # noqa: E402
from mtfscan.data import clean  # noqa: E402
from mtfscan.decision import _n  # noqa: E402
from mtfscan.invest import plan_new_money  # noqa: E402
from mtfscan.model import WinModel  # noqa: E402
from mtfscan.setups import FEATURES  # noqa: E402


def test_utc_intraday_converted_to_ist():
    idx = pd.DatetimeIndex(["2026-01-05 03:45", "2026-01-05 04:00"], tz="UTC")
    df = pd.DataFrame({"Open": [1, 1], "High": [2, 2], "Low": [1, 1], "Close": [1.5, 1.5], "Volume": [1, 1]}, index=idx)
    out = clean(df)
    assert out.index[0] == pd.Timestamp("2026-01-05 09:15")


def test_utc_daily_keeps_date():
    idx = pd.DatetimeIndex(["2026-01-05", "2026-01-06"], tz="UTC")
    df = pd.DataFrame({"Open": [1, 1], "High": [2, 2], "Low": [1, 1], "Close": [1.5, 1.5], "Volume": [1, 1]}, index=idx)
    assert list(clean(df).index) == [pd.Timestamp("2026-01-05"), pd.Timestamp("2026-01-06")]


def test_zero_risk_does_not_crash():
    o = h = l = c = np.array([100.0, 101, 102])
    simulate(o, h, l, c, 0, 1, 100.0, 100.0, 105.0, 2)


def test_zero_expectancy_is_not_minus_nine():
    assert _n(0.0) == 0 and _n(None) == 0


def test_invest_plan_spends_most_money():
    prices = {"NIFTYBEES": 286.64, "JUNIORBEES": 788.98, "BANKBEES": 630.73, "GOLDBEES": 111.91, "MON100": 302.35}
    pn = plan_new_money(2000, prices, {})
    assert pn["₹"].sum() >= 1900 and pn.attrs["left"] < min(prices.values())


def test_gate_threshold_per_side():
    rng = np.random.default_rng(0)
    n = 3000
    df = pd.DataFrame(rng.random((n, len(FEATURES))), columns=FEATURES)
    df["direction"] = np.where(rng.random(n) < 0.5, 1, -1)
    df["win"] = (rng.random(n) < 0.5 + 0.2 * (df["direction"] == 1)).astype(int)
    df["passes_rules"] = True
    m = WinModel()
    th = m._side_thresholds(__import__("mtfscan.model", fromlist=["_gbm"])._gbm().fit(df[FEATURES], df["win"]), df)
    assert set(th) == {1, -1} and th[1] > th[-1]
