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


def test_invest_plan_ignores_zero_price():
    prices = {"NIFTYBEES": 0.0, "JUNIORBEES": 788.98, "BANKBEES": -5.0, "GOLDBEES": 111.91, "MON100": 302.35}
    pn = plan_new_money(2000, prices, {})              # must return, not hang
    assert pn.loc[pn["ETF"] == "NIFTYBEES", "Kharido (units)"].item() == 0


def test_logit_handles_nan_features():
    from mtfscan.config import make_settings
    rng = np.random.default_rng(1)
    n = 600
    df = pd.DataFrame(rng.random((n, len(FEATURES))), columns=FEATURES)
    df.iloc[::7, 3] = np.nan
    df["win"] = (rng.random(n) < 0.5).astype(int)
    df["date"] = pd.date_range("2015-01-01", periods=n, freq="D")
    df["exit_date"] = df["date"] + pd.Timedelta(days=20)
    df["passes_rules"], df["fill"], df["stop_loss"], df["r"] = True, 100.0, 95.0, 0.1
    cfg = make_settings("swing", use_tuned=False)
    cfg.ml_min_trades = 100
    m = WinModel()._fit_logit(df, cfg)
    assert m.pipe is not None and m.metrics["train_trades"] < int(n * 0.7)    # purged


def test_tickers_deduplicated():
    from mtfscan.pipeline import unique_tickers
    assert unique_tickers(["RELIANCE", "RELIANCE.NS", "TCS", " "]) == ["RELIANCE.NS", "TCS.NS"]


def test_size_mult_values():
    rng = np.random.default_rng(2)
    n = 3000
    df = pd.DataFrame(rng.random((n, len(FEATURES))), columns=FEATURES)
    df["direction"] = 1
    df["win"] = (rng.random(n) < 0.3 + 0.4 * df[FEATURES[3]]).astype(int)
    df["passes_rules"] = True
    from mtfscan.model import _gbm
    m = WinModel()
    m.gbm = _gbm().fit(df[FEATURES], df["win"])
    m.threshold = m._side_thresholds(m.gbm, df)
    p = m.gbm.predict_proba(df[FEATURES])[:, 1]
    p = p[p >= m.threshold[1]]
    m.size_cuts = {1: (float(np.quantile(p, 1 / 3)), float(np.quantile(p, 2 / 3)))}
    vals = {m.size_mult(dict(zip(FEATURES, r))) for r in df[FEATURES].to_numpy()[:300]}
    assert vals <= {0.5, 1.0, 1.5} and len(vals) == 3


def test_split_fix():
    from mtfscan.data import fix_unadjusted_splits
    idx = pd.bdate_range("2024-01-01", periods=4)
    df = pd.DataFrame({"Open": [100, 101, 51, 52], "High": [102, 103, 53, 54], "Low": [99, 100, 50, 51],
                       "Close": [101, 102, 52, 53], "Volume": [10, 10, 20, 20]}, index=idx)
    out = fix_unadjusted_splits(df)
    assert abs(out["Close"].iloc[1] - 51) < 1e-9 and out["Volume"].iloc[0] == 20
    crash = df.copy(); crash.loc[idx[2], ["Open", "High", "Low", "Close"]] = [60, 61, 59, 60]
    assert fix_unadjusted_splits(crash)["Close"].iloc[1] == 102          # real crash, not a split ratio


def test_apply_real_splits():
    from mtfscan.data import apply_splits
    idx = pd.bdate_range("2024-01-01", periods=4)
    df = pd.DataFrame({"Open": [100, 100, 50, 50], "High": [101] * 2 + [51] * 2, "Low": [99] * 2 + [49] * 2,
                       "Close": [100, 100, 50, 50], "Volume": [10, 10, 20, 20], "Delivery": [5, 5, 10, 10]}, index=idx)
    out = apply_splits(df, pd.Series([2.0], index=[idx[2]]))
    assert out["Close"].tolist() == [50, 50, 50, 50] and out["Delivery"].tolist() == [10, 10, 10, 10]


def test_portfolio_size_col_guard():
    from mtfscan.portfolio import simulate_portfolio
    d = pd.Timestamp("2024-01-01")
    t = pd.DataFrame([{"ticker": "A", "date": d, "exit_date": d + pd.Timedelta(days=5), "side": "LONG",
                       "passes_rules": True, "score": 1, "fill": 100.0, "stop_loss": 95.0, "exit": 110.0,
                       "outcome": "TARGET", "m": m} for m in (np.nan, 0.0, -1.0)])
    r = simulate_portfolio(t, 100000, 1, 5, 0.25, 14.75, size_col="m")
    assert r["trades"] == 3 and (r["trades_df"]["shares"] == 200).all()


def test_size_oos_from_fold_models():
    from mtfscan.config import make_settings, apply_style
    rng = np.random.default_rng(3)
    n = 6000
    df = pd.DataFrame(rng.random((n, len(FEATURES))), columns=FEATURES)
    df["direction"] = 1
    df["win"] = (rng.random(n) < 0.35 + 0.3 * df[FEATURES[3]]).astype(int)
    df["passes_rules"] = True
    df["date"] = pd.to_datetime("2012-01-01") + pd.to_timedelta(np.sort(rng.integers(0, 365 * 8, n)), unit="D")
    df["exit_date"] = df["date"] + pd.Timedelta(days=20)
    df["r"] = np.where(df["win"] == 1, 0.8, -1.0)
    cfg = apply_style(make_settings("swing", use_tuned=False), "highwin")
    m = WinModel(); m._fit_gate(df, cfg)
    s = m.picked_oos["size_oos"]
    assert set(s.unique()) <= {0.5, 1.0, 1.5} and s.nunique() == 3


def test_notify_split_and_dry_run(capsys):
    from mtfscan import notify
    text = "\n".join(f"line {i} " + "x" * 90 for i in range(200))
    parts = notify.split(text)
    assert all(len(p) <= 4096 for p in parts) and "\n".join(parts) == text
    assert notify.send("hello", dry_run=True) == "printed" and "hello" in capsys.readouterr().out


def test_notify_missing_env_and_mock_send(monkeypatch):
    from mtfscan import notify
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False); monkeypatch.delenv("TELEGRAM_CHAT_ID", raising=False)
    assert notify.send("hi").startswith("skipped")
    calls = []

    class R:
        status_code = 200
    assert notify.send("a\nb", token="T", chat_id="C", post=lambda u, d: calls.append((u, d)) or R()).startswith("sent")
    assert calls and calls[0][0].endswith("/botT/sendMessage") and calls[0][1]["chat_id"] == "C"


def test_journal_auto_close_and_atomic_save(tmp_path):
    from types import SimpleNamespace
    from mtfscan import journal
    from mtfscan.config import make_settings, apply_style
    cfg = apply_style(make_settings("swing", use_tuned=False), "highwin")
    idx = pd.bdate_range("2026-01-01", periods=8)
    base = pd.DataFrame({"Open": [100, 100, 99, 101, 104, 106, 108, 109], "High": [101, 101, 100, 103, 106, 109, 110, 111],
                         "Low": [99, 99, 97.5, 100, 103, 105, 107, 108], "Close": [100, 100, 99, 102, 105, 108, 109, 110]},
                        index=idx, dtype=float)
    j = pd.DataFrame([{"id": "A|LONG|98", "signal_time": idx[0], "ticker": "A.NS", "signal": "BUY LIMIT", "side": "LONG",
                       "entry": 98.0, "stop_loss": 94.0, "target": 106.0, "rr": 2.0, "probability": 0.6,
                       "expectancy_r": 0.2, "valid_until": idx[0] + pd.offsets.BDay(10), "status": "PENDING"}],
                     columns=journal.COLS)
    j = journal.update(j, {"A.NS": SimpleNamespace(base=base)}, cfg)
    assert j.loc[0, "status"] == "WIN" and j.loc[0, "r"] > 0
    journal.save(j, cfg, str(tmp_path))
    assert len(journal.load(cfg, str(tmp_path))) == 1 and not list(tmp_path.glob("*.tmp"))


def test_drift_rule():
    from mtfscan.journal import drift
    ok = pd.DataFrame({"status": ["WIN"] * 12 + ["LOSS"] * 8, "r": [0.8] * 12 + [-1.0] * 8})
    bad = pd.DataFrame({"status": ["WIN"] * 5 + ["LOSS"] * 20, "r": [0.8] * 5 + [-1.0] * 20})
    assert not drift(ok.head(10), 0.2)["warning"]            # too few trades: no verdict
    assert not drift(ok, 0.1)["warning"] and drift(bad, 0.2)["warning"]


def test_notify_tz_aware_exit_time_and_network_error():
    from types import SimpleNamespace
    from mtfscan import notify
    from mtfscan.config import make_settings
    j = pd.DataFrame([{"ticker": "A.NS", "status": "WIN", "side": "LONG", "entry": 100.0, "stop_loss": 95.0,
                       "target": 110.0, "r": 1.2, "exit_time": pd.Timestamp.now(tz="UTC")}])
    res = {"cfg": make_settings("swing", use_tuned=False), "plan": {"capital": 1000, "positions": [], "notes": []},
           "now": pd.Timestamp.now(), "markets": [], "stats": {}}
    assert "A band: WIN" in notify.digest(res, j)

    def boom(u, d):
        raise ConnectionError("offline")
    out = notify.send("x\n" * 3, token="T", chat_id="C", post=boom)
    assert out.startswith("failed") and "0 bheje" in out


def test_email_mocked_smtp(monkeypatch):
    from mtfscan import notify
    monkeypatch.setenv("EMAIL_USER", "me@x.com"); monkeypatch.setenv("EMAIL_APP_PASSWORD", "pw")
    monkeypatch.setenv("EMAIL_TO", "a@x.com, b@x.com")
    sent = {}

    class FakeSMTP:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, u, p): sent["login"] = (u, p)
        def sendmail(self, f, to, m): sent["to"], sent["msg"] = to, m
    assert notify.send_email("<b>Zone Trader</b>\nline", smtp_factory=FakeSMTP) == "sent"
    assert sent["to"] == ["a@x.com", "b@x.com"] and sent["login"] == ("me@x.com", "pw")
    monkeypatch.delenv("EMAIL_TO")
    assert notify.send_email("x").startswith("skipped")


def test_drift_ignores_nan_r():
    from mtfscan.journal import drift
    df = pd.DataFrame({"status": ["WIN"] * 25, "r": [0.5] * 20 + [np.nan] * 5})
    assert drift(df, 0.1)["closed"] == 20


def test_sleeve_non_numeric_size():
    from mtfscan.multi_alpha import trade_sleeve
    idx = pd.bdate_range("2024-01-01", periods=30)
    C = pd.DataFrame({"A": np.linspace(100, 110, 30)}, index=idx)
    t = pd.DataFrame([{"ticker": "A", "date": idx[2], "exit_date": idx[10], "fill": 100.6, "stop_loss": 95.0,
                       "exit": 103.0, "score": 1, "m": ""}])
    assert len(trade_sleeve(t, C, 100000, 1, 5, size_col="m").attrs["trades"]) == 1


def test_digest_with_real_position_shape():
    from mtfscan import notify
    from mtfscan.config import make_settings, apply_style
    cfg = apply_style(make_settings("swing", use_tuned=False), "highwin")
    x = {"ticker": "SAIL.NS", "signal": "BUY LIMIT", "entry": 155.82, "stop_loss": 146.07, "target": 175.32,
         "shares": 51, "amount": 7947, "sector": "Basic Materials", "probability": 0.62, "t1": 163.13, "t1_qty": 25,
         "hold": {"unit": "day", "median": 14, "p75": 22}}
    res = {"cfg": cfg, "plan": {"capital": 25000, "positions": [x], "notes": []}, "now": pd.Timestamp("2026-12-08 19:03"),
           "markets": [], "stats": {}}
    line = notify.digest(res).split("\n")[4]
    assert "T1 163.13 par 25 becho" in line and "~14 din hold" in line
    x["hold"] = None
    assert "hold" not in notify.digest(res).split("\n")[4]


def test_plan_puts_near_setups_first():
    from mtfscan.allocator import plan
    from mtfscan.config import make_settings, apply_style
    cfg = apply_style(make_settings("swing", use_tuned=False), "highwin")
    cfg.capital, cfg.max_positions = 50000, 2

    def dec(t, dist, p):
        return {"ticker": t, "signal": "BUY LIMIT", "fund": None, "confidence": None, "live_price": None, "explain": "",
                "plan": {"side": "LONG", "entry": 100.0, "stop_loss": 95.0, "target": 110.0, "risk": 5.0, "rr": 2.0,
                         "expectancy_r": 0.2, "probability": 0.62, "p_ai": p, "dist_pct": dist, "hold": None,
                         "reasons": [], "signal": "BUY LIMIT", "status": "NEAR", "entry_tf": "D", "pattern": "DBR"}}
    out = plan([dec("FAR.NS", 6.0, 0.9), dec("NEAR1.NS", 1.0, 0.6), dec("NEAR2.NS", 2.0, 0.5)], cfg)
    assert [x["ticker"] for x in out["positions"]] == ["NEAR1.NS", "NEAR2.NS"]


def test_gold_sleeve_split_and_digest():
    import pandas as pd
    from mtfscan import notify
    from mtfscan.pipeline import gold_plan
    idx = pd.date_range("2026-01-01", periods=5, freq="D")
    g = gold_plan({"GOLDBEES.NS": pd.DataFrame({"Close": [110.0, 111, 112, 113, 112.5]}, index=idx)}, 10000)
    assert g["units"] == 88 and g["amount"] == 10000
    assert gold_plan({}, 10000)["units"] is None
    res = {"cfg": None, "plan": {"capital": 20000, "positions": [], "notes": []}, "total_capital": 50000,
           "mom_share": 0.4, "gold_share": 0.2, "gold": g, "state": "CLOSED"}
    txt = notify.digest(res)
    assert "momentum 40% / zones 40% / gold 20%" in txt
    assert "GOLDBEES: ~88 units" in txt and "January" in txt


def _dec(t, dist, p):
    return {"ticker": t, "signal": "BUY LIMIT", "fund": None, "confidence": None, "live_price": None, "explain": "",
            "plan": {"side": "LONG", "entry": 100.0, "stop_loss": 95.0, "target": 110.0, "risk": 5.0, "rr": 2.0,
                     "expectancy_r": 0.2, "probability": 0.62, "p_ai": p, "dist_pct": dist, "hold": None,
                     "reasons": [], "signal": "BUY LIMIT", "status": "NEAR", "entry_tf": "D", "pattern": "DBR"}}


def test_plan_skips_open_tickers_and_unknown_distance_is_far():
    from mtfscan.allocator import plan
    from mtfscan.config import make_settings, apply_style
    cfg = apply_style(make_settings("swing", use_tuned=False), "highwin")
    cfg.capital, cfg.max_positions = 50000, 2
    out = plan([_dec("HELD.NS", 0.5, 0.9), _dec("NODIST.NS", None, 0.8), _dec("NEAR.NS", 2.0, 0.5),
                _dec("FAR.NS", 6.0, 0.6)], cfg, skip=["HELD.NS"])
    assert [x["ticker"] for x in out["positions"]] == ["NEAR.NS", "NODIST.NS"]   # None sorts with the far ones


def test_gold_plan_bad_price():
    import numpy as np
    import pandas as pd
    from mtfscan.pipeline import gold_plan
    idx = pd.date_range("2026-01-01", periods=3, freq="D")
    for last in (0.0, -5.0, np.nan):
        g = gold_plan({"GOLDBEES.NS": pd.DataFrame({"Close": [110.0, 111.0, last]}, index=idx)}, 10000)
        if last != last:                                   # NaN last row -> previous valid close is used
            assert g["price"] == 111.0 and g["units"] == 90
        else:
            assert g["units"] is None and g["price"] is None


def test_order_diff_and_state(tmp_path):
    from mtfscan import orders

    def pos(t, e, sl=90.0, tg=120.0, q=10):
        return {"ticker": t + ".NS", "entry": e, "stop_loss": sl, "target": tg, "shares": q, "t1": None, "t1_qty": None}
    assert orders.load_last(str(tmp_path)) is None
    orders.save_last(str(tmp_path), [pos("A", 100), pos("B", 200), pos("C", 300), pos("D", 50)])
    prev = orders.load_last(str(tmp_path))
    d = orders.diff(prev, [pos("A", 100.05), pos("B", 205), pos("E", 10)], held=["D.NS"])
    got = {x["ticker"]: x["action"] for x in d}
    assert got == {"A": "SAME", "B": "MODIFY", "E": "NEW", "C": "CANCEL"}     # D bought -> not cancel
    assert [x["action"] for x in d] == ["NEW", "MODIFY", "CANCEL", "SAME"]
    assert ("entry", 200.0, 205.0) in [x for x in d if x["ticker"] == "B"][0]["changes"]


def test_digest_shows_todo():
    from mtfscan import notify
    from mtfscan.orders import diff
    p = {"ticker": "SAIL.NS", "entry": 155.8, "stop_loss": 146.1, "target": 175.3, "shares": 51, "t1": 163.1, "t1_qty": 25}
    res = {"cfg": None, "plan": {"capital": 40000, "positions": [], "notes": []}, "total_capital": 100000,
           "mom_share": 0.4, "gold_share": 0.2, "state": "CLOSED", "order_diff": diff([], [p])}
    txt = notify.digest(res)
    assert "Dhan mein aaj sirf ye karo" in txt and "➕ <b>SAIL</b> naya order: BUY 51 @ 155.80" in txt


def test_weekly_zone_touched_earlier_this_week_is_not_fresh():
    """Weekly touch_dates carry Friday's label, so mid-week the daily bars must decide freshness."""
    from types import SimpleNamespace

    from mtfscan.config import Settings
    from mtfscan.decision import evaluate_live
    from mtfscan.zones import Zone

    days = pd.to_datetime(["2026-12-07", "2026-12-08", "2026-12-09"])      # Mon-Wed
    base = pd.DataFrame({"Open": 110.0, "High": 112.0, "Low": [99.0, 108.0, 108.0], "Close": 110.0,
                         "Volume": 1000}, index=days)
    old = pd.Timestamp("2026-11-06")
    zone = Zone("demand", "W", "DBR", 100.0, 95.0, old, old, pd.Timestamp("2026-12-04"), 1, 2.0, 3.0, 0.5,
                touch_dates=[pd.Timestamp("2026-12-11")])
    asked = []
    mkt = SimpleNamespace(cfg=Settings(), next_day=days[-1] + pd.Timedelta(days=1), base=base,
                          zones_at=lambda t, tfs=None, kind=None: [zone] if tfs == ("W",) else [],
                          setup=lambda z, t: asked.append(t))
    evaluate_live(mkt, None, pd.DataFrame())
    assert asked == []                                  # Monday already tested it
    base.loc[days[0], "Low"] = 108.0
    evaluate_live(mkt, None, pd.DataFrame())
    assert len(asked) == 1                              # untouched zone is still offered
