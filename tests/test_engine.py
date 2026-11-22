"""Run: python -m pytest tests -q   (or: python tests/test_engine.py)"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mtfscan.backtest import backtest_market, summarize  # noqa: E402
from mtfscan.config import Settings  # noqa: E402
from mtfscan.decision import decide, evaluate_live  # noqa: E402
from mtfscan.model import WinModel  # noqa: E402
from mtfscan.data import build_timeframes, intraday_from_15m  # noqa: E402
from mtfscan.setups import Market as _Market  # noqa: E402


def Market(t, daily, cfg, index=None):
    return _Market(t, build_timeframes(daily), cfg, index)
from mtfscan.zones import active_zones, zone_candidates  # noqa: E402


def detect_zones(df, tf, cfg):
    """zones alive right after the last bar"""
    return active_zones(zone_candidates(df, tf, cfg), df.index[-1] + pd.Timedelta(days=1), cfg)


def frame(rows, start="2024-01-01"):
    idx = pd.bdate_range(start, periods=len(rows))
    df = pd.DataFrame(rows, columns=["Open", "High", "Low", "Close"], index=idx)
    df["Volume"] = 1000
    return df


def drifting(n, price=100.0):
    """Quiet candles with alternating direction, range ~2."""
    rows = []
    for i in range(n):
        o = price
        c = price + (0.6 if i % 2 == 0 else -0.6)
        rows.append([o, max(o, c) + 0.7, min(o, c) - 0.7, c])
        price = c
    return rows, price


def dbr_rows():
    rows, p = drifting(30)                         # p ends at 100
    rows += [[p, p + 0.5, p - 6.2, p - 6.0]]       # leg-in: strong drop to 94
    rows += [[94.0, 95.0, 93.4, 94.3], [94.3, 94.9, 93.6, 94.1]]   # 2 base candles
    rows += [[94.1, 101.2, 94.0, 101.0]]           # explosive leg-out up
    q = 101.0
    for _ in range(6):                             # price runs away
        rows.append([q, q + 1.8, q - 0.3, q + 1.5]); q += 1.5
    return rows


def test_dbr_demand_zone_found():
    df = frame(dbr_rows())
    zones = [z for z in detect_zones(df, "D", Settings()) if z.kind == "demand"]
    assert zones, "expected a demand zone"
    z = max(zones, key=lambda z: z.formed)
    assert z.pattern == "DBR"
    assert z.base_count == 2
    assert abs(z.proximal - 94.3) < 1e-9      # top of base bodies
    assert abs(z.distal - 93.4) < 1e-9        # lowest wick of base/leg-out
    assert z.touches_before(df.index[-1] + pd.Timedelta(days=1)) == 0


def test_zone_dropped_when_broken():
    rows = dbr_rows()
    rows += [[110, 110.5, 92.0, 92.5]]         # closes below distal 93.4
    zones = [z for z in detect_zones(frame(rows), "D", Settings()) if z.kind == "demand"]
    assert not any(abs(z.proximal - 94.3) < 1e-9 for z in zones)


def test_touch_counted():
    rows = dbr_rows()
    rows += [[104, 104.5, 94.0, 95.0], [95.0, 99.0, 94.8, 98.5]]  # one retest, holds
    zones = [z for z in detect_zones(frame(rows), "D", Settings()) if z.kind == "demand"]
    z = next(z for z in zones if abs(z.proximal - 94.3) < 1e-9)
    assert len(z.touch_dates) == 1


def synthetic_daily(seed=7, n=2600, drift=0.0005):
    rng = np.random.default_rng(seed)
    idx = pd.bdate_range("2016-01-01", periods=n)
    rets = rng.normal(drift, 0.012, n)
    # occasional bursts make bases + explosive legs
    for i in rng.choice(np.arange(50, n), 60, replace=False):
        rets[i - 3 : i] *= 0.15
        rets[i] = rng.choice([-1, 1]) * rng.uniform(0.04, 0.07)
    close = 500 * np.exp(np.cumsum(rets))
    open_ = np.r_[close[0], close[:-1]]
    spread = np.abs(rng.normal(0, 0.004, n)) * close
    high = np.maximum(open_, close) + spread
    low = np.minimum(open_, close) - spread
    return pd.DataFrame({"Open": open_, "High": high, "Low": low, "Close": close, "Volume": 1e5}, index=idx)


def test_no_lookahead_in_setup():
    """A setup decided on date t must not change if we delete all data after t."""
    cfg = Settings()
    full = synthetic_daily()
    m_full = Market("X", full, cfg)
    t = full.index[1800]
    cut = Market("X", full.iloc[:1800], cfg)        # data strictly before t
    zs = [z for z in m_full.zones_at(t, tfs=("D",)) if z.known < t]
    assert zs
    for z in zs[:10]:
        twin = next(c for c in cut.zones["D"] if c.formed == z.formed and c.kind == z.kind)
        assert twin.known == z.known
        a, b = m_full.setup(z, t), cut.setup(twin, t)
        assert (a["entry"], a["stop_loss"], a["target"], a["score"]) == (b["entry"], b["stop_loss"], b["target"], b["score"])
        assert a["features"] == b["features"]


def test_full_pipeline_runs():
    cfg = Settings()
    m = Market("SYNTH.NS", synthetic_daily(), cfg)
    trades = pd.DataFrame(backtest_market(m))
    assert len(trades) > 20
    assert (trades["hold_bars"] <= cfg.max_hold_bars).all()
    assert summarize(trades)["trades"] == len(trades)
    cfg.ml_min_trades = 50
    model = WinModel().fit(trades, cfg)
    plans = evaluate_live(m, model, trades)
    for p in plans:
        if p["direction"] == 1:
            assert p["stop_loss"] < p["entry"] < p["target"]
            assert p["max_loss"] <= cfg.capital * cfg.risk_per_trade_pct / 100 + 1
        else:
            assert p["stop_loss"] > p["entry"] > p["target"]
    assert decide(m, plans)["signal"] in ("BUY NOW", "BUY LIMIT", "WAIT FOR PRICE", "SELL / AVOID", "NO TRADE")


def _statements(rev, ni, ebit, intr, assets, cl, eq, debt, ocf, fcf):
    cols = pd.to_datetime(["2026-03-31", "2025-03-31", "2024-03-31", "2023-03-31"])
    mk = lambda d: pd.DataFrame({k: v for k, v in d.items()}, index=cols).T
    inc = mk({"TotalRevenue": rev, "NetIncome": ni, "EBIT": ebit, "InterestExpense": intr})
    bal = mk({"TotalAssets": assets, "CurrentLiabilities": cl, "StockholdersEquity": eq, "TotalDebt": debt})
    cf = mk({"OperatingCashFlow": ocf, "FreeCashFlow": fcf})
    return inc, bal, cf


def test_fundamentals_strong_and_weak():
    from mtfscan.fundamentals import evaluate, metrics_from_yahoo
    good_info = {"longName": "Good Co", "sector": "Technology", "marketCap": 5e11, "trailingPE": 25,
                 "returnOnEquity": 0.24, "profitMargins": 0.18, "debtToEquity": 10, "currentRatio": 2.1}
    good = metrics_from_yahoo(good_info, *_statements(
        rev=[1500, 1300, 1150, 1000], ni=[270, 230, 200, 170], ebit=[380, 330, 290, 250], intr=[-10, -10, -9, -9],
        assets=[2000, 1800, 1600, 1400], cl=[400, 380, 350, 300], eq=[1200, 1050, 950, 850], debt=[100, 110, 120, 130],
        ocf=[300, 250, 210, 180], fcf=[220, 180, 150, 120]))
    f = evaluate("GOOD.NS", good)
    assert f.grade == "STRONG", (f.score, [(c.name, c.status) for c in f.checks])
    assert abs(good["sales_cagr_3y_pct"] - 14.47) < 0.1

    bad_info = {"sector": "Industrials", "marketCap": 8e9, "trailingPE": None, "returnOnEquity": -0.05,
                "profitMargins": -0.03, "debtToEquity": 280, "currentRatio": 0.7}
    bad = metrics_from_yahoo(bad_info, *_statements(
        rev=[900, 950, 1000, 980], ni=[-30, 10, 40, 35], ebit=[20, 60, 90, 85], intr=[-40, -38, -35, -30],
        assets=[3000, 2900, 2800, 2700], cl=[1500, 1400, 1300, 1200], eq=[800, 830, 820, 790], debt=[2200, 2100, 2000, 1900],
        ocf=[-10, 5, 30, 20], fcf=[-80, -60, -20, -30]))
    f = evaluate("BAD.NS", bad)
    assert f.grade == "WEAK" and len(f.flags) >= 2


def test_fundamentals_bank_and_unknown():
    from mtfscan.fundamentals import evaluate
    f = evaluate("BANK.NS", {"sector": "Financial Services", "roe_pct": 17, "net_margin_pct": 22, "pe": 18, "pb": 2.5,
                             "debt_to_equity": 9.0, "sales_cagr_3y_pct": 15, "profit_cagr_3y_pct": 18,
                             "loss_making_now": False, "market_cap_cr": 500000})
    assert not any(c.name == "Debt / Equity" for c in f.checks)   # banks run on borrowed money by design
    assert f.grade == "STRONG"
    assert evaluate("X.NS", {}).grade == "UNKNOWN"


def synthetic_15m(seed=3, days=70, drift=0.0):
    """Start-labelled 15-minute NSE-session bars with occasional bursts."""
    rng = np.random.default_rng(seed)
    starts = []
    for d in pd.bdate_range("2026-08-03", periods=days):
        starts += list(pd.date_range(d + pd.Timedelta(hours=9, minutes=15), periods=25, freq="15min"))
    idx = pd.DatetimeIndex(starts)
    n = len(idx)
    rets = rng.normal(drift, 0.0025, n)
    for i in rng.choice(np.arange(30, n), 80, replace=False):
        rets[i - 3 : i] *= 0.15
        rets[i] = rng.choice([-1, 1]) * rng.uniform(0.008, 0.015)
    close = 1000 * np.exp(np.cumsum(rets))
    open_ = np.r_[close[0], close[:-1]]
    sp = np.abs(rng.normal(0, 0.0008, n)) * close
    return pd.DataFrame({"Open": open_, "High": np.maximum(open_, close) + sp, "Low": np.minimum(open_, close) - sp,
                         "Close": close, "Volume": rng.integers(1000, 5000, n).astype(float)}, index=idx)


def test_intraday_frames_and_no_lookahead():
    from mtfscan.config import make_settings
    cfg = make_settings("intraday", use_tuned=False)
    tfs = intraday_from_15m(synthetic_15m())
    assert tfs["15m"].index[0].strftime("%H:%M") == "09:30"            # end-labelled
    assert set(tfs["1h"].index.strftime("%H:%M")) <= {"10:15", "11:15", "12:15", "13:15", "14:15", "15:15", "15:30"}
    assert (tfs["1d"].index.strftime("%H:%M") == "15:30").all()
    full = _Market("I", tfs, cfg)
    t = tfs["15m"].index[1200]
    cut = _Market("I", {k: v[v.index < t] for k, v in tfs.items()}, cfg)
    zs = [z for z in full.zones_at(t, tfs=("15m",))]
    assert zs
    for z in zs[:8]:
        twin = next(c for c in cut.zones["15m"] if c.formed == z.formed and c.kind == z.kind)
        a, b = full.setup(z, t), cut.setup(twin, t)
        assert a["features"] == b["features"] and a["target"] == b["target"]


def test_intraday_trades_close_same_day():
    from mtfscan.config import make_settings
    cfg = make_settings("intraday", use_tuned=False)
    m = _Market("I", intraday_from_15m(synthetic_15m(seed=9)), cfg)
    tr = pd.DataFrame(backtest_market(m))
    assert len(tr) > 10
    assert (pd.to_datetime(tr["date"]).dt.normalize() == pd.to_datetime(tr["exit_date"]).dt.normalize()).all()
    assert set(tr["side"]) == {"LONG", "SHORT"}
    late = tr[pd.to_datetime(tr["date"]).dt.time > pd.Timestamp("14:45").time()]
    assert not late["passes_rules"].any()


def test_journal_tracks_outcomes():
    import tempfile
    from mtfscan import journal
    cfg = Settings()
    daily = synthetic_daily(seed=11)
    early = Market("J.NS", daily.iloc[:2000], cfg)
    z = next(z for z in early.zones_at(early.next_day, tfs=("D",), kind="demand")
             if z.touches_before(early.next_day) == 0)
    s = early.setup(z, early.next_day)
    s.update(probability=0.5, expectancy_r=0.5)
    dec = {"ticker": "J.NS", "signal": "BUY LIMIT", "plan": s, "asof": daily.index[1999]}
    d = tempfile.mkdtemp()
    j = journal.record(journal.load(cfg, d), [dec], cfg)
    j = journal.record(j, [dec], cfg)                     # same signal twice -> tracked once
    assert len(j) == 1 and j.iloc[0]["status"] == "PENDING"
    journal.save(j, cfg, d)
    later = Market("J.NS", daily, cfg)                     # next run, more data
    j = journal.update(journal.load(cfg, d), {"J.NS": later}, cfg)
    assert j.iloc[0]["status"] in ("WIN", "LOSS", "TIME-EXIT", "EXPIRED")
    assert "Live track record" in journal.summary_html(j)


def test_allocator_respects_charges():
    from mtfscan.allocator import plan
    cfg = Settings()
    mk = lambda t, entry, risk, er: {"ticker": t, "signal": "BUY NOW", "explain": "", "fund": None, "confidence": "LOW",
                                    "plan": {"entry": entry, "stop_loss": entry - risk, "target": entry + 3 * risk,
                                             "risk": risk, "rr": 3.0, "probability": 0.3, "expectancy_r": er,
                                             "side": "LONG", "hold": None, "reasons": []}}
    decs = [mk("A", 100, 4, 0.3), mk("B", 200, 8, 0.25), mk("C", 50, 2, 0.2)]
    cfg.risk_per_trade_pct = 1.0
    small = plan(decs, cfg, capital=2000)
    assert small["positions"] == [] and small["alternative"]          # 1% of 2000 is too small after DP
    big = plan(decs, cfg, capital=200000)
    assert 1 <= len(big["positions"]) <= cfg.max_positions
    assert all(p["expected_rs"] > 0 for p in big["positions"])
    assert sum(p["amount"] for p in big["positions"]) + big["cash"] == 200000
    assert all(p["max_loss"] <= 200000 * 0.01 + cfg.dp_charge + 1 for p in big["positions"])


def test_cross_check_and_tickers():
    from mtfscan.data import normalize_ticker
    from mtfscan.sources import cross_check
    d = synthetic_daily(seed=5).iloc[-100:]
    assert cross_check(d, d)[0]
    bad = d.copy(); bad["Close"] *= 1.03
    assert not cross_check(bad, d)[0]
    assert normalize_ticker("bajaj-auto") == "BAJAJ-AUTO.NS" and normalize_ticker("M&M") == "M&M.NS"
    assert normalize_ticker("BTC-USD") == "BTC-USD" and normalize_ticker("^NSEI") == "^NSEI"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
