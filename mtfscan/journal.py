"""Signal journal = live track record (forward test).

Every run:
  1. new actionable signals (BUY NOW / BUY LIMIT / SHORT ...) are appended to journal/<mode>_signals.csv
  2. older signals are re-checked with the newest prices: did the limit order fill?
     did it hit target or stop-loss? (same rules as the backtest)
Over weeks this becomes the most honest number you have: how the system did on
days it had never seen, exactly as it told you at the time.
"""
import html
from pathlib import Path

import numpy as np
import pandas as pd

from .backtest import simulate

ACTIONABLE = {"BUY NOW", "BUY LIMIT", "SHORT NOW", "SHORT LIMIT"}
COLS = ["id", "signal_time", "ticker", "signal", "side", "entry", "stop_loss", "target", "rr", "probability",
        "expectancy_r", "valid_until", "status", "fill_time", "exit_time", "exit", "r"]


def path_for(cfg, folder="journal"):
    Path(folder).mkdir(exist_ok=True)
    return Path(folder) / f"{cfg.profile}_signals.csv"


def load(cfg, folder="journal") -> pd.DataFrame:
    p = path_for(cfg, folder)
    if not p.exists():
        return pd.DataFrame(columns=COLS)
    df = pd.read_csv(p)
    for c in ("signal_time", "valid_until", "fill_time", "exit_time"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    return df


def record(df: pd.DataFrame, decisions, cfg) -> pd.DataFrame:
    rows = []
    for d in decisions:
        p = d["plan"]
        if d["signal"] not in ACTIONABLE or p is None:
            continue
        t = d["asof"]
        valid = (t.normalize() + pd.Timedelta(hours=15, minutes=30)) if cfg.intraday else t + pd.offsets.BDay(10)
        rid = f"{d['ticker']}|{p['side']}|{p['entry']}"
        open_same = df[(df["id"] == rid) & df["status"].isin(["PENDING", "OPEN"])] if len(df) else []
        if len(open_same):
            continue                                  # same setup already being tracked
        rows.append({"id": rid, "signal_time": t, "ticker": d["ticker"], "signal": d["signal"], "side": p["side"],
                     "entry": p["entry"], "stop_loss": p["stop_loss"], "target": p["target"], "rr": p["rr"],
                     "probability": p["probability"], "expectancy_r": p["expectancy_r"], "valid_until": valid,
                     "status": "PENDING"})
    if rows:
        df = pd.concat([df, pd.DataFrame(rows)], ignore_index=True) if len(df) else pd.DataFrame(rows, columns=COLS)
    return df


def update(df: pd.DataFrame, markets: dict, cfg) -> pd.DataFrame:
    """Re-score PENDING/OPEN signals with the latest candles."""
    df = df.copy()
    for c in ("signal_time", "valid_until", "fill_time", "exit_time"):       # NaN-only columns -> datetime
        df[c] = pd.to_datetime(df[c], errors="coerce")
    for c in ("exit", "r"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for i, r in df[df["status"].isin(["PENDING", "OPEN"])].iterrows():
        m = markets.get(r["ticker"])
        if m is None:
            continue
        b = m.base
        idx = b.index
        o, h, l, c = (b[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
        start = idx.searchsorted(r["signal_time"], side="right")
        if start >= len(b):
            continue
        d = 1 if r["side"] == "LONG" else -1
        stop = idx.searchsorted(r["valid_until"], side="right")
        hit = (l[start:stop] <= r["entry"]) if d == 1 else (h[start:stop] >= r["entry"])
        if not hit.any():
            if stop < len(b) or idx[-1] >= r["valid_until"]:
                df.at[i, "status"] = "EXPIRED"        # order never filled in time
            continue
        f = start + int(np.argmax(hit))
        last = min(len(b) - 1, f + cfg.max_hold_bars)
        if cfg.intraday:
            same_day = np.nonzero(idx.normalize() == idx[f].normalize())[0]
            last = min(last, same_day[-1])
        fill, exit_px, outcome, j = simulate(o, h, l, c, f, d, r["entry"], r["stop_loss"], r["target"], last,
                                             cfg.be_trigger_r, cfg.partial_r, cfg.partial_frac)   # same rules as backtest
        df.at[i, "fill_time"] = idx[f]
        day_done = not cfg.intraday or idx[-1].normalize() > idx[f].normalize() or idx[-1].time() >= pd.Timestamp("15:30").time()
        if outcome is None and (last < len(b) - 1 or (cfg.intraday and day_done)):
            outcome = "TIME"
        if outcome is None:
            df.at[i, "status"] = "OPEN"
            continue
        risk = abs(r["entry"] - r["stop_loss"]) or 1e-9          # planned risk
        rr = (d * (exit_px - fill) - cfg.cost_pct / 100 * fill) / risk
        df.at[i, "status"] = {"TARGET": "WIN", "SL": "LOSS"}.get(outcome, "TIME-EXIT")
        df.at[i, "exit_time"], df.at[i, "exit"], df.at[i, "r"] = idx[j], round(float(exit_px), 2), round(float(rr), 3)
    return df


def save(df, cfg, folder="journal"):
    from .data import atomic_write

    atomic_write(path_for(cfg, folder), lambda tmp: df.to_csv(tmp, index=False))


def drift(df: pd.DataFrame, backtest_avg_r: float, min_trades: int = 20) -> dict:
    """Is the live record clearly worse than the backtest?  Not 'is it negative': resampling the real
    AI-picked trades of 2023-26 (avg +0.23R), 15 trades come out negative ~19% of the time by pure luck
    (false alarm 1 in 5). Warning only when live avg R is > 2 standard errors below the backtest average,
    after 20+ closed trades: false alarm ~2.4%."""
    done = (pd.to_numeric(df.loc[df["status"].isin(["WIN", "LOSS", "TIME-EXIT"]), "r"], errors="coerce").dropna()
            if len(df) else pd.Series(dtype=float))
    n = len(done)
    out = {"closed": n, "live_win_pct": round((done > 0).mean() * 100, 1) if n else None,
           "live_avg_r": round(done.mean(), 3) if n else None, "backtest_avg_r": backtest_avg_r, "warning": False,
           "note": ""}
    if n < min_trades:
        out["note"] = f"Sirf {n} trades band hue — {min_trades}+ ke baad hi live vs backtest ka faisla."
        return out
    se = done.std(ddof=1) / np.sqrt(n)
    out["se"] = round(se, 3)
    if backtest_avg_r is not None and done.mean() < backtest_avg_r - 2 * se:
        out["warning"] = True
        out["note"] = (f"⚠️ Live avg {done.mean():+.2f}R backtest {backtest_avg_r:+.2f}R se 2 SE ({se:.2f}) se zyada neeche — "
                       "naye trades rok ke dekho kya badla.")
    else:
        out["note"] = "Live result backtest ki normal range mein hai."
    return out


def summary_html(df: pd.DataFrame) -> str:
    E = lambda v: html.escape("" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v))
    if df is None or not len(df):
        return ("<h2>Live track record (forward test)</h2><p class='note'>Abhi tak koi signal record nahi hua. "
                "Har run ke signals yahan save honge aur agle runs mein unka asli result check hoga.</p>")
    done = df[df["status"].isin(["WIN", "LOSS", "TIME-EXIT"])]
    r = pd.to_numeric(done["r"], errors="coerce")
    stats = (f"<ul><li>Total signals: <b>{len(df)}</b> · fill nahi hue (expired): {int((df['status'] == 'EXPIRED').sum())}"
             f" · chal rahe: {int(df['status'].isin(['PENDING', 'OPEN']).sum())}</li>"
             f"<li>Poore hue trades: <b>{len(done)}</b>"
             + (f" · win rate <b>{(r > 0).mean() * 100:.0f}%</b> · avg <b>{r.mean():+.2f} R</b> · total <b>{r.sum():+.1f} R</b>" if len(done) else "")
             + "</li></ul>")
    if len(done) < 30:
        stats += "<p class='note'>30+ poore trades hone tak in numbers par zyada bharosa mat karo — sample chhota hai.</p>"
    recent = df.sort_values("signal_time", ascending=False).head(20)
    rows = "".join(f"<tr><td class='l'>{E(x.signal_time)}</td><td class='l'>{E(x.ticker)}</td><td>{E(x.signal)}</td>"
                   f"<td>{E(x.entry)}</td><td>{E(x.stop_loss)}</td><td>{E(x.target)}</td><td>{E(x.status)}</td><td>{E(x.r)}</td></tr>"
                   for x in recent.itertuples())
    return ("<h2>Live track record (forward test)</h2><p class='note'>System ne pehle jo signals diye the, unka asli result "
            "(naye data se check). Ye backtest se bhi zyada imaandar number hai.</p>" + stats +
            "<table><tr><th>Signal time</th><th>Stock</th><th>Signal</th><th>Entry</th><th>SL</th><th>Target</th>"
            f"<th>Status</th><th>R</th></tr>{rows}</table>")
