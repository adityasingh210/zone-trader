"""Side-test lab: honest backtests of extra strategies. Does NOT touch the main system (app.py / scan.py).

Run (needs daily CSVs and, for intraday, 15-minute CSVs - one file per stock, columns Date,Open,High,Low,Close,Volume):
  python experiments/side_test.py --daily-dir data/daily --intra-dir data/15m --watchlist watchlist_105.txt

Rules common to all tests
  * Signals use only information up to the signal bar; entries at the NEXT bar's open (market order -> fill 100%).
  * Swing: 0.25% round-trip charges + 0.05% slippage each side + Rs 14.75 DP per sell; 5 positions max,
    1% of equity risked per trade, max 20% of equity per stock; daily mark-to-market.
    Periods: 2016-22 (in-sample) vs 2023-26 (unseen).
  * Intraday: Rs 40 brokerage per round trip + 0.05% of turnover (STT/slippage); exit by 3:15 PM; 1% risk,
    max 3 trades a day, max capital/3 per trade, no leverage. Periods: 2017-19 vs 2020 (data available).
Survivorship: a fixed watchlist of TODAY's stocks flatters every swing result a little (stocks that crashed
out of the list are missing). Compare strategies with each other, not with the absolute numbers.
"""
import argparse
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mtfscan.data import load_csv  # noqa: E402
from mtfscan.multi_alpha import metrics, trade_sleeve  # noqa: E402

SWING_COST, SLIP, DP = 0.25, 0.05, 14.75


# ----------------------------------------------------------------------------------------------- helpers
def atr(df, n=14):
    pc = df["Close"].shift(1)
    tr = pd.concat([df["High"] - df["Low"], (df["High"] - pc).abs(), (df["Low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def rsi(c, n=2):
    d = c.diff()
    up, dn = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean(), (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def _walk(df, i_sig, sl, exit_rule, max_hold):
    """Enter at open of i_sig+1. Each later bar: stop first (gap -> open), then exit_rule(j) on the close
    -> sell at next open. Returns (fill, exit_px, j_exit) or None."""
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    f = i_sig + 1
    if f >= len(df):
        return None
    fill = o[f] * (1 + SLIP / 100)
    if fill <= sl:
        return None
    for j in range(f, min(len(df), f + max_hold)):
        if l[j] <= sl:
            return fill, (o[j] if o[j] < sl and j > f else sl) * (1 - SLIP / 100), j
        if exit_rule(j) and j + 1 < len(df):
            return fill, o[j + 1] * (1 - SLIP / 100), j + 1
    j = min(len(df) - 1, f + max_hold)
    if j + 1 >= len(df) and f + max_hold >= len(df):
        return None                                   # not finished yet
    return fill, c[j] * (1 - SLIP / 100), j


def swing_trades(df, tk, name):
    c, h, l = df["Close"], df["High"], df["Low"]
    sma200, sma50, sma5, ema20 = c.rolling(200).mean(), c.rolling(50).mean(), c.rolling(5).mean(), c.ewm(span=20, adjust=False).mean()
    a = atr(df)
    if name == "RSI-2":
        sig = (c > sma200) & (rsi(c, 2) < 10)
        ex = lambda j: c.iat[j] > sma5.iat[j]
        hold, stop = 7, lambda i: c.iat[i] - 2 * a.iat[i]
    elif name == "IBS":
        ibs = (c - l) / (h - l).replace(0, np.nan)
        sig = (c > sma200) & (ibs < 0.20)
        ex = lambda j: c.iat[j] > h.iat[j - 1]
        hold, stop = 5, lambda i: c.iat[i] - 2 * a.iat[i]
    elif name == "20EMA-pullback":
        rng5 = (h.rolling(5).max() - l.rolling(5).min()) / c
        sig = (c > sma50) & (sma50 > sma200) & (rng5 < 0.06) & ((c - ema20).abs() < 0.5 * a)
        ex = lambda j: c.iat[j] < ema20.iat[j]
        hold, stop = 30, lambda i: l.iloc[i - 4:i + 1].min()
    else:
        raise ValueError(name)
    out, busy_until = [], -1
    for i in np.flatnonzero(sig.to_numpy()):
        if i <= busy_until or i < 200:
            continue
        sl = stop(i)
        r = _walk(df, i, sl, ex, hold)
        if r is None:
            continue
        fill, exit_px, j = r
        busy_until = j
        out.append({"ticker": tk, "date": df.index[i + 1], "exit_date": df.index[j], "fill": fill, "stop_loss": sl,
                    "exit": exit_px, "score": 0.0, "side": "LONG", "passes_rules": True})
    return out


def swing_summary(trades, closes, capital, start, end, seeds=8):
    """Median over random same-day orderings (a 5-slot portfolio depends a lot on which trades get in)."""
    if trades.empty:
        return {}
    rows = []
    t = trades[(trades["date"] >= start) & (trades["date"] < end)]
    for s in range(seeds):
        tt = t.assign(score=np.random.default_rng(s).random(len(t)))
        eq = trade_sleeve(tt, closes, capital, 1, 5, cost_pct=SWING_COST, dp_charge=DP, start=start, end=end)
        log = eq.attrs["trades"]
        m = metrics(eq)
        charges = (SWING_COST / 100 * (log["q"] * log["fill"]).sum() + DP * len(log)) if len(log) else 0
        rows.append({**m, "Trades": len(log), "Win %": round((log["pnl"] > 0).mean() * 100, 1) if len(log) else 0,
                     "Net P&L": round(eq.iloc[-1] - capital), "Charges": round(charges)})
    return pd.DataFrame(rows).median(numeric_only=True).round(2).to_dict()


# ----------------------------------------------------------------------------------------------- intraday
def _vwap(g):
    tp = (g["High"] + g["Low"] + g["Close"]) / 3
    return (tp * g["Volume"]).cumsum() / g["Volume"].cumsum().replace(0, np.nan)


def _exit_intraday(g, f, d, sl, tgt):
    h, l, c, t = g["High"].to_numpy(), g["Low"].to_numpy(), g["Close"].to_numpy(), g.index
    for j in range(f, len(g)):
        if t[j].time() > pd.Timestamp("15:15").time():
            return c[j - 1] if j > f else c[j], j
        if (l[j] <= sl) if d == 1 else (h[j] >= sl):
            return sl, j
        if j > f and ((h[j] >= tgt) if d == 1 else (l[j] <= tgt)):
            return tgt, j
    return c[-1], len(g) - 1


def intraday_trades(d15, tk, name):
    out = []
    days = list(d15.groupby(d15.index.normalize()))
    vol_avg = d15["Volume"].rolling(25 * 20, min_periods=25 * 5).mean().shift(1)     # ~20 days of 15m bars
    for k, (day, g) in enumerate(days):
        if len(g) < 20 or k == 0:
            continue
        prev = days[k - 1][1]
        pdh, pdl, pc = prev["High"].max(), prev["Low"].min(), prev["Close"].iloc[-1]
        o, h, l, c = (g[x].to_numpy(float) for x in ("Open", "High", "Low", "Close"))
        t, vw = g.index, _vwap(g).to_numpy()
        va = vol_avg.reindex(t).to_numpy()
        trade = None
        if name == "ORB+VWAP+Vol":
            orh, orl = h[0], l[0]
            for i in range(1, len(g) - 1):
                if t[i].time() > pd.Timestamp("11:00").time():
                    break
                volok = va[i] == va[i] and g["Volume"].iat[i] > 1.5 * va[i]
                if c[i] > orh and c[i] > vw[i] and volok:
                    trade = (i + 1, 1, orl); break
                if c[i] < orl and c[i] < vw[i] and volok:
                    trade = (i + 1, -1, orh); break
        elif name == "VWAP-pullback":
            if t[1].time() != pd.Timestamp("09:30").time():
                continue
            move = c[1] / pc - 1                                # by 9:45 (close of the 9:30 bar)
            d = 1 if move > 0.015 else -1 if move < -0.015 else 0
            if d:
                for i in range(2, len(g) - 1):
                    if t[i].time() > pd.Timestamp("13:00").time():
                        break
                    if d == 1 and l[i] <= vw[i] and c[i] > vw[i]:
                        trade = (i + 1, 1, l[i]); break
                    if d == -1 and h[i] >= vw[i] and c[i] < vw[i]:
                        trade = (i + 1, -1, h[i]); break
        elif name == "PDH/PDL-gap":
            gu, gd = o[0] / pdh - 1, 1 - o[0] / pdl
            if 0.008 <= gu <= 0.025 and c[0] > o[0]:
                trade = (1, 1, l[0])
            elif 0.008 <= gd <= 0.025 and c[0] < o[0]:
                trade = (1, -1, h[0])
        if trade is None:
            continue
        f, d, sl = trade
        fill = o[f]
        risk = d * (fill - sl)
        if risk <= 0:
            continue
        ex, j = _exit_intraday(g, f, d, sl, fill + d * 2 * risk)
        out.append({"ticker": tk, "date": t[f], "side": "LONG" if d == 1 else "SHORT", "fill": fill, "stop_loss": sl,
                    "exit": ex, "d": d})
    return out


def intraday_summary(tr, capital, start, end, max_per_day=3):
    t = tr[(tr["date"] >= start) & (tr["date"] < end)].sort_values("date")
    if t.empty:
        return {}
    daily, charges, n, wins = {}, 0.0, 0, 0
    for day, g in t.groupby(t["date"].dt.normalize()):
        pnl = 0.0
        for _, r in g.head(max_per_day).iterrows():
            risk = abs(r["fill"] - r["stop_loss"])
            q = math.floor(min(capital * 0.01 / risk, capital / max_per_day / r["fill"]))
            if q < 1:
                continue
            ch = 40 + 0.0005 * q * (r["fill"] + r["exit"])
            p = r["d"] * (r["exit"] - r["fill"]) * q - ch
            pnl += p; charges += ch; n += 1; wins += p > 0
        daily[day] = pnl
    eq = capital + pd.Series(daily).sort_index().cumsum()
    eq = pd.concat([pd.Series([capital], index=[eq.index[0] - pd.Timedelta(days=1)]), eq])
    m = metrics(eq)
    return {**m, "Trades": n, "Win %": round(wins / max(n, 1) * 100, 1), "Net P&L": round(eq.iloc[-1] - capital),
            "Charges": round(charges)}


def zone_short_trades(intra_dir):
    """Supply-zone SHORTS from the main engine on 15m data (intraday mode), re-priced with intraday charges."""
    from mtfscan.backtest import backtest_market
    from mtfscan.config import make_settings
    from mtfscan.data import intraday_from_15m
    from mtfscan.setups import IndexContext, Market

    cfg = make_settings("intraday", use_tuned=False)
    cfg.allow_short_trades = True
    idx = IndexContext(intraday_from_15m(load_csv(os.path.join(intra_dir, "^NSEI.csv"))), cfg)
    out = []
    for f in sorted(os.listdir(intra_dir)):
        if f.startswith("^") or not f.endswith(".csv"):
            continue
        try:
            tr = backtest_market(Market(f[:-4], intraday_from_15m(load_csv(os.path.join(intra_dir, f))), cfg, idx))
        except Exception:
            continue
        out += [dict(ticker=x["ticker"], date=x["date"], side=x["side"], fill=x["fill"], stop_loss=x["stop_loss"],
                     exit=x["exit"], d=-1) for x in tr if x["side"] == "SHORT" and x["passes_rules"]]
    return out


# ----------------------------------------------------------------------------------------------- zones fill-rate
def zone_fill_rate(daily_dir, tickers, days_valid=10):
    """For every live demand zone, sampled weekly: how far was price from the entry, and did price reach the
    entry within `days_valid` trading days? -> fill rate by distance."""
    from mtfscan.config import apply_style, make_settings
    from mtfscan.data import build_timeframes
    from mtfscan.setups import IndexContext, Market

    cfg = apply_style(make_settings("swing", use_tuned=False), "highwin")
    idx = IndexContext(build_timeframes(load_csv(os.path.join(daily_dir, "^NSEI.csv"))), cfg)
    rows = []
    for tk in tickers:
        p = os.path.join(daily_dir, f"{tk}.csv")
        if not os.path.exists(p):
            continue
        try:
            m = Market(tk, build_timeframes(load_csv(p)), cfg, idx)
        except Exception:
            continue
        b = m.base
        lo, cl, ix = b["Low"].to_numpy(), b["Close"].to_numpy(), b.index
        for tf in cfg.entry_timeframes:
            for z in m.zones[tf]:
                if z.direction != 1:
                    continue
                s = ix.searchsorted(z.known, side="right")
                hit = np.flatnonzero(lo[s:] <= z.proximal)
                end = s + (hit[0] if len(hit) else len(ix) - s)
                for i in range(s, end, 5):
                    if i + days_valid >= len(ix):
                        break
                    dist = (cl[i] - z.proximal) / cl[i] * 100
                    if 0 <= dist <= 20:
                        rows.append({"date": ix[i], "dist": dist, "filled": bool((lo[i + 1:i + 1 + days_valid] <= z.proximal).any())})
    r = pd.DataFrame(rows)
    if r.empty:
        return r
    r["bucket"] = pd.cut(r["dist"], [0, 1, 2.5, 4, 7, 10, 20], include_lowest=True)
    return r.groupby("bucket", observed=True)["filled"].agg(["count", "mean"]).rename(columns={"mean": "fill_rate"})


# ----------------------------------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--daily-dir", required=True)
    ap.add_argument("--intra-dir")
    ap.add_argument("--watchlist", default="watchlist_105.txt")
    ap.add_argument("--capital", type=float, default=50000)
    a = ap.parse_args()
    tickers = [x.split("#")[0].strip() for x in Path(a.watchlist).read_text().splitlines() if x.split("#")[0].strip()]
    tickers = [t.replace(".NS", "") for t in tickers if not t.endswith("BEES") and t not in ("MON100", "MAFANG")]
    data = {}
    for tk in tickers:
        p = os.path.join(a.daily_dir, f"{tk}.csv")
        if os.path.exists(p):
            try:
                data[tk] = load_csv(p)
            except Exception:
                pass
    closes = pd.DataFrame({k: v["Close"] for k, v in data.items()}).sort_index()
    print(f"Universe: {len(data)} stocks from {a.watchlist}   capital Rs {a.capital:,.0f}\n")

    board = []
    for name in ("RSI-2", "IBS", "20EMA-pullback"):
        tr = pd.DataFrame([x for tk, df in data.items() for x in swing_trades(df, tk, name)])
        for per, (s, e) in {"2016-22": ("2016-01-01", "2023-01-01"), "2023-26": ("2023-01-01", "2027-01-01")}.items():
            board.append({"Strategy": name, "Type": "swing", "Period": per, "Fill rate": "100% (market)",
                          **swing_summary(tr, closes, a.capital, s, e)})
        print("done", name)
    if a.intra_dir:
        intra = {}
        for f in sorted(os.listdir(a.intra_dir)):
            if f.endswith(".csv") and not f.startswith("^"):
                try:
                    intra[f[:-4]] = load_csv(os.path.join(a.intra_dir, f))
                except Exception:
                    pass
        tests = {n: pd.DataFrame([x for tk, df in intra.items() for x in intraday_trades(df, tk, n)])
                 for n in ("ORB+VWAP+Vol", "VWAP-pullback", "PDH/PDL-gap")}
        tests["Supply-zone SHORT 15m"] = pd.DataFrame(zone_short_trades(a.intra_dir))
        for name, tr in tests.items():
            fr = "limit (zone touch)" if "zone" in name else "100% (market)"
            for per, (s, e) in {"2017-19": ("2017-01-01", "2020-01-01"), "2020": ("2020-01-01", "2021-01-01")}.items():
                board.append({"Strategy": name, "Type": "intraday", "Period": per, "Fill rate": fr,
                              **(intraday_summary(tr, a.capital, s, e) if not tr.empty else {})})
            print("done", name)
    cols = ["Strategy", "Type", "Period", "Trades", "Fill rate", "Win %", "CAGR %", "Net P&L", "Sharpe", "Max DD %",
            "Charges", "Worst year %"]
    b = pd.DataFrame(board)
    print("\n=== LEADERBOARD ===")
    print(b[[c for c in cols if c in b]].to_string(index=False))
    print("\n=== Zones: limit-order fill rate by distance from entry (fills within 10 trading days) ===")
    print(zone_fill_rate(a.daily_dir, list(data)).round(3).to_string())
    return b


if __name__ == "__main__":
    main()
