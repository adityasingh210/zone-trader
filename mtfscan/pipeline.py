"""The whole analysis in one function, shared by the command line (scan.py) and the app (app.py)."""
from pathlib import Path
from types import SimpleNamespace

import pandas as pd

from . import journal, orders
from .allocator import plan as make_plan
from .backtest import backtest_market, summarize
from .config import apply_style, make_settings
from .data import load_profile_data, load_with_checks, normalize_ticker
from .decision import decide, evaluate_live
from .fundamentals import evaluate as eval_fund, fetch_fundamentals, load_override
from .live import market_state, now_ist
from .live_strategies import breakout_signals, momentum_picks, rebalance_info
from .model import WinModel
from .setups import IndexContext, Market
from .tuner import tune

DEFAULTS = dict(mode="swing", tickers=[], watchlist=None, capital=None, risk=None, min_rr=None, min_prob=None,
                csv_dir=None, refresh=False, no_fundamentals=False, fundamentals_csv=None, no_index=False,
                tune=False, ignore_tuned=False, journal_dir="journal", source="auto", style="highwin",
                mom_share=0.5, gold_share=0.0)


def gold_plan(dailies, amount, ticker="GOLDBEES"):
    """Fixed gold sleeve (tested: 40/40/20 zones/momentum/GOLDBEES, yearly rebalance -> better Sharpe and Max DD
    in 2016-22 and 2023-26). Returns units to hold at today's close, or None if GOLDBEES data is missing."""
    import math
    df = next((d for t, d in dailies.items() if t.replace(".NS", "") == ticker), None)
    if df is None or not len(df):
        return {"ticker": ticker, "amount": round(amount), "price": None, "units": None}
    px = pd.to_numeric(df["Close"], errors="coerce").dropna()
    px = float(px.iloc[-1]) if len(px) else float("nan")
    if not math.isfinite(px) or px <= 0:                 # bad/missing last price -> no unit count
        return {"ticker": ticker, "amount": round(amount), "price": None, "units": None}
    return {"ticker": ticker, "amount": round(amount), "price": px, "units": math.floor(amount / px)}


def read_watchlist(path):
    return [s for s in (l.split("#")[0].strip() for l in Path(path).read_text().splitlines()) if s]


def unique_tickers(symbols):
    """Normalise and de-duplicate, keeping order: RELIANCE and RELIANCE.NS -> scanned once."""
    return list(dict.fromkeys(normalize_ticker(s) for s in symbols if str(s).strip()))


def run(opts=None, log=print, progress=None, **kw):
    a = SimpleNamespace(**{**DEFAULTS, **(vars(opts) if opts else {}), **kw})
    cfg = make_settings(a.mode, use_tuned=not a.ignore_tuned)
    if not cfg.intraday:
        apply_style(cfg, a.style)
    if a.capital: cfg.capital = a.capital
    total_capital = cfg.capital
    mom_share = 0.0 if a.mode == "intraday" else float(a.mom_share or 0)
    gold_share = 0.0 if a.mode == "intraday" else float(getattr(a, "gold_share", 0) or 0)
    if mom_share + gold_share > 1:
        raise ValueError("momentum + gold share cannot exceed 100% of capital")
    cfg.capital = total_capital * (1 - mom_share - gold_share)   # zone/breakout part
    if a.risk: cfg.risk_per_trade_pct = a.risk
    if a.min_rr: cfg.min_rr = a.min_rr
    if a.min_prob: cfg.min_probability = a.min_prob
    if cfg.tuned_info:
        log(f"Using tuned settings from {cfg.tuned_info['date']}: {cfg.tuned_info['params']}")

    symbols = list(a.tickers) + (read_watchlist(a.watchlist) if a.watchlist else [])
    if not symbols:
        raise ValueError("Koi stock nahi diya (tickers ya watchlist)")
    res = {"cfg": cfg, "errors": [], "market_line": "", "now": now_ist(), "state": market_state()}

    # 0) market (Nifty) context
    index = None
    if not a.no_index:
        try:
            index = IndexContext(load_profile_data(cfg.index_ticker, cfg, a.csv_dir, a.refresh), cfg)
            mt = index.trend_at(cfg.tfs[1], index.tfs[cfg.tfs[1]].index[-1] + pd.Timedelta(days=1))
            res["market_trend"] = mt
            res["market_line"] = f" · Nifty {cfg.tf_names[cfg.tfs[1]]} trend: <b>{mt}</b>"
            log(f"Market (Nifty) {cfg.tf_names[cfg.tfs[1]]} trend: {mt}")
        except Exception as e:
            log(f"  ! market index not loaded ({e}) - continuing without it")

    # 1) data + zones
    markets = []
    log(f"[{cfg.profile}] Loading data and finding zones...")
    syms = list(dict.fromkeys(symbols))
    from concurrent.futures import ThreadPoolExecutor, as_completed

    tick = unique_tickers(syms)
    loaded, done = {}, 0
    with ThreadPoolExecutor(max_workers=1 if a.csv_dir else 6) as ex:      # downloads in parallel (I/O bound)
        futs = {ex.submit(load_with_checks, t, cfg, a.source, a.csv_dir, a.refresh): t for t in tick}
        for fu in as_completed(futs):
            t = futs[fu]
            try:
                loaded[t] = fu.result()
            except Exception as e:
                loaded[t] = e
            done += 1
            if progress:
                progress(0.6 * done / len(tick), f"Data: {t} ({done}/{len(tick)})")
    for i, t in enumerate(tick):
        try:
            if isinstance(loaded[t], Exception):
                raise loaded[t]
            tfs, ok, notes, live = loaded[t]
            if len(tfs[cfg.tfs[0]]) < 300:
                raise ValueError(f"only {len(tfs[cfg.tfs[0]])} {cfg.tfs[0]} bars, need 300+")
            m = Market(t, tfs, cfg, index)
            m.data_ok, m.data_notes, m.live = ok, notes, live
            if not ok:
                log(f"  ! {t}: {'; '.join(notes)}")
            markets.append(m)
        except Exception as e:
            res["errors"].append(f"{t}: {e}")
            log(f"  ! {t}: {e}")
        if progress and i % 25 == 0:
            progress(0.6 + 0.1 * i / len(tick), f"Zones: {t}")
    if not markets:
        raise RuntimeError("No data loaded.")
    res["markets"] = markets

    # monthly momentum + daily breakout (swing only)
    if not cfg.intraday:
        dailies = {m.ticker: m.tfs["D"] for m in markets if not m.ticker.startswith("^")}
        res["momentum"] = momentum_picks(dailies, total_capital * mom_share, dp_charge=cfg.dp_charge) if mom_share else pd.DataFrame()
        res["rebalance"] = rebalance_info(max(d.index[-1] for d in dailies.values()))
        bo = breakout_signals(dailies)
        if len(bo):
            import math
            ev = cfg.capital
            bo["shares"] = [max(0, min(math.floor(ev * cfg.risk_per_trade_pct / 100 / max(c - sl, 1e-9)), math.floor(ev / 5 / c)))
                            for c, sl in zip(bo["close"], bo["stop_loss"])]
            bo["amount"] = (bo["shares"] * bo["close"]).round()
        res["breakouts"] = bo
        res["total_capital"], res["mom_share"], res["gold_share"] = total_capital, mom_share, gold_share
        res["gold"] = gold_plan(dailies, total_capital * gold_share) if gold_share else None

    if a.tune:
        log("Tuning settings (walk-forward)...")
        res["tune"] = tune(markets, cfg, log=log)

    # 2) backtest
    if progress:
        progress(0.72, "Backtest chal raha hai...")
    log(f"Backtesting {len(markets)} stocks...")
    trades = pd.DataFrame([tr for m in markets for tr in backtest_market(m)])
    passed = trades[trades["passes_rules"]] if not trades.empty else trades
    stats = {}
    for side in (("LONG", "SHORT") if cfg.allow_short_trades else ("LONG",)):
        if not passed.empty:
            s = summarize(passed[passed["side"] == side])
            if s["trades"]:
                stats[side] = s
    res.update(trades=trades, stats=stats)

    # 3) AI model
    if progress:
        progress(0.82, "AI model train ho raha hai...")
    res["model"] = model = WinModel().fit(trades, cfg) if not trades.empty else None

    # 4) fundamentals
    funds = {}
    cfg.use_fundamentals = not a.no_fundamentals
    if cfg.use_fundamentals:
        log("Checking fundamentals...")
        ov_path = a.fundamentals_csv or (Path(a.csv_dir) / "fundamentals.csv" if a.csv_dir else None)
        override = load_override(ov_path)
        if progress:
            progress(0.88, "Fundamentals...")
        need = [m.ticker for m in markets if not m.ticker.startswith("^")]
        fetched = {}
        if not a.csv_dir:
            def _f(t):
                try:
                    return fetch_fundamentals(t, refresh=a.refresh)
                except Exception as e:
                    log(f"  ! fundamentals {t}: {e}")
                    return {}
            with ThreadPoolExecutor(max_workers=6) as ex:
                fetched = dict(zip(need, ex.map(_f, need)))
        for t in need:
            base = t.replace(".NS", "").replace(".BO", "")
            ov = override.get(t) or override.get(base) or {}
            metrics, src = dict(fetched.get(t) or {}), "yahoo"
            if ov:
                metrics.update({k: v for k, v in ov.items() if v is not None})
                src = "your CSV" if len(ov) >= len(metrics) else "yahoo + your CSV"
            funds[t] = eval_fund(t, metrics, src)
    res["funds"] = funds

    # 5) decisions + plan
    res["decisions"] = [decide(m, evaluate_live(m, model, trades), funds.get(m.ticker)) for m in markets]
    # 6) journal first (to know what is already bought), then the plan
    j = journal.load(cfg, a.journal_dir)
    j = journal.update(j, {m.ticker: m for m in markets}, cfg)
    held = sorted(set(j.loc[j["status"] == "OPEN", "ticker"])) if len(j) and "status" in j else []
    res["plan"] = make_plan(res["decisions"], cfg, skip=held)
    res["plan"]["held"] = [t.replace(".NS", "") for t in held]
    if a.mode != "intraday":                         # broker to-do list vs the last message
        res["order_diff"] = orders.diff(orders.load_last(a.journal_dir), res["plan"]["positions"], held)
        orders.save_last(a.journal_dir, res["plan"]["positions"])
    j = journal.record(j, res["decisions"], cfg)
    journal.save(j, cfg, a.journal_dir)
    res["journal"] = j
    if progress:
        progress(1.0, "Ho gaya")
    return res
