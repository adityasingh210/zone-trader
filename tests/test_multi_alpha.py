"""v12: combined portfolio engine + sector cap."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mtfscan.multi_alpha import combine, metrics, momentum_sleeve, trade_sleeve  # noqa: E402


def _closes():
    idx = pd.bdate_range("2020-01-01", periods=400)
    rng = np.random.default_rng(0)
    return pd.DataFrame({f"S{i}": 100 * np.exp(np.cumsum(rng.normal(0.0005, 0.02, len(idx)))) for i in range(12)},
                        index=idx)


def _trades(C, n=60, seed=1):
    rng = np.random.default_rng(seed)
    rows = []
    for _ in range(n):
        s = f"S{rng.integers(12)}"; i = int(rng.integers(0, 380)); j = i + int(rng.integers(3, 15))
        px = C[s].iloc[i]
        rows.append({"ticker": s, "date": C.index[i], "exit_date": C.index[min(j, 399)], "fill": px,
                     "stop_loss": px * 0.95, "exit": C[s].iloc[min(j, 399)], "score": rng.random()})
    return pd.DataFrame(rows)


def test_no_double_spending():
    C = _closes()
    eq = trade_sleeve(_trades(C, 200), C, 10000, 5, 5)   # very busy: many same-day signals, big risk
    assert eq.min() > 0 and len(eq.attrs["trades"]) > 0     # the sleeve asserts cash never goes negative


def test_combined_equity_is_sum_of_sleeves():
    C = _closes()
    a = trade_sleeve(_trades(C), C, 50000, 1, 5)
    b = momentum_sleeve(C, 50000, top_n=3, lookback=60, skip=5)
    c = combine({"a": a, "b": b})
    assert abs(c.iloc[0] - 100000) < 1 and abs(c.iloc[-1] - (a.iloc[-1] + b.iloc[-1])) < 1e-6


def test_metrics_keys():
    eq = pd.Series(np.linspace(100, 150, 300), index=pd.bdate_range("2021-01-01", periods=300))
    m = metrics(eq)
    assert m["Max DD %"] == 0 and m["CAGR %"] > 0 and set(m) >= {"Sharpe", "Sortino", "Calmar", "Worst year %"}


def test_sector_cap_blocks_same_sector():
    C = _closes()
    d = C.index[10]
    t = pd.DataFrame([{"ticker": f"S{i}", "date": d, "exit_date": C.index[30], "fill": C[f"S{i}"].iloc[10],
                       "stop_loss": C[f"S{i}"].iloc[10] * 0.9, "exit": C[f"S{i}"].iloc[30], "score": 1 - i / 10}
                      for i in range(4)])
    sec = {f"S{i}": "Bank" for i in range(4)}
    no_cap = trade_sleeve(t, C, 100000, 2, 5).attrs["trades"]
    cap = trade_sleeve(t, C, 100000, 2, 5, sector_of=sec, max_sector_pct=0.30).attrs["trades"]
    assert len(no_cap) == 4 and len(cap) < 4
    assert (cap["q"] * cap["fill"]).sum() <= 0.30 * 100000 + 1


def test_allocator_sector_cap():
    from mtfscan.allocator import _sector_ok
    from mtfscan.config import make_settings
    cfg = make_settings("swing", use_tuned=False)
    cfg.max_sector_pct = 0.3
    chosen = [{"sector": "Bank", "amount": 25000}]
    assert not _sector_ok({"sector": "Bank", "amount": 10000}, chosen, 100000, cfg)
    assert _sector_ok({"sector": "IT", "amount": 10000}, chosen, 100000, cfg)
    assert _sector_ok({"sector": "Unknown", "amount": 90000}, chosen, 100000, cfg)


def test_sleeve_ignores_shorts_rule_fails_and_bad_fill():
    C = _closes()
    t = _trades(C, 30)
    t["side"], t["passes_rules"], t["m"] = "LONG", True, np.nan
    bad = t.head(3).copy(); bad["side"] = "SHORT"
    bad2 = t.head(3).copy(); bad2["passes_rules"] = False
    bad3 = t.head(3).copy(); bad3["fill"] = [0.0, -5.0, np.nan]
    a = trade_sleeve(t, C, 100000, 1, 5, size_col="m")
    b = trade_sleeve(pd.concat([t, bad, bad2, bad3]), C, 100000, 1, 5, size_col="m")
    assert a.equals(b)


def test_sortino_flat_down_days():
    idx = pd.bdate_range("2021-01-01", periods=6)
    eq = pd.Series([100, 99, 98.01, 97.0299, 96.059601, 97.0], index=idx)   # identical -1% days
    assert np.isfinite(metrics(eq)["Sortino"])


def test_worst_year_includes_first_day_gap():
    idx = pd.to_datetime(["2021-12-30", "2021-12-31", "2022-01-03", "2022-06-01", "2022-12-30"])
    eq = pd.Series([100, 100, 80, 85, 90], index=idx)          # overnight -20% into 2022
    assert metrics(eq)["Worst year %"] == -10.0
