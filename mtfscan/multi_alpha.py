"""Multi-alpha portfolio: Zones (AI) + Monthly momentum + 52-week breakout in ONE capital pool.

Each strategy gets a fixed share of the starting capital as its own "sleeve" with its own cash, so money
can never be spent twice (a sleeve can only buy with cash it actually has). Every sleeve is marked to
market DAILY with closing prices, so Sharpe / Sortino / drawdown see the real day-to-day swings.
Costs on every trade: cost_pct of the traded value (round trip) + DP charge per sell.
"""
import math

import numpy as np
import pandas as pd


def trade_sleeve(trades: pd.DataFrame, closes: pd.DataFrame, capital: float, risk_pct: float, max_pos: int,
                 cost_pct=0.25, dp_charge=14.75, sells_per_trade=1, size_col=None, start=None, end=None,
                 sector_of=None, max_sector_pct=None):
    """Daily equity of a trade list (zones / breakout). Fills at `fill` on `date`, exits at `exit` on `exit_date`.
    sector_of / max_sector_pct: optional sector cap (share of equity per sector, at cost)."""
    t = trades.copy()
    if "side" in t:                                     # this sleeve's math is long-only
        t = t[t["side"] == "LONG"]
    if "passes_rules" in t:
        t = t[t["passes_rules"].astype(bool)]
    t = t[pd.to_numeric(t["fill"], errors="coerce") > 0]
    t["date"], t["exit_date"] = pd.to_datetime(t["date"]), pd.to_datetime(t["exit_date"])
    days = closes.index
    if start is not None:
        days = days[days >= pd.Timestamp(start)]
        t = t[t["date"] >= pd.Timestamp(start)]
    if end is not None:
        days = days[days < pd.Timestamp(end)]
        t = t[t["date"] < pd.Timestamp(end)]
    t = t.sort_values(["date", "score"], ascending=[True, False])
    by_day = {d: g for d, g in t.groupby("date")}
    px = closes.reindex(days).ffill()
    cash, pos, eq, log = float(capital), [], [], []       # pos: dict(ticker, q, fill, exit_date, exit, sector)
    for d in days:
        keep = []
        for p in pos:                                     # exits first (money comes back same day)
            if p["exit_date"] <= d:
                cash += p["q"] * p["exit"] - cost_pct / 100 * p["q"] * p["fill"] - dp_charge * sells_per_trade
                log.append({**p, "pnl": p["q"] * (p["exit"] - p["fill"]) - cost_pct / 100 * p["q"] * p["fill"]
                            - dp_charge * sells_per_trade})
            else:
                keep.append(p)
        pos = keep
        mark = lambda p: p["q"] * (px.at[d, p["ticker"]] if p["ticker"] in px.columns and px.at[d, p["ticker"]] == px.at[d, p["ticker"]] else p["fill"])
        equity = cash + sum(mark(p) for p in pos)
        for _, r in by_day.get(d, pd.DataFrame()).iterrows():
            if len(pos) >= max_pos or any(p["ticker"] == r["ticker"] for p in pos):
                continue
            risk_ps = abs(r["fill"] - r["stop_loss"])
            if risk_ps <= 0:
                continue
            m = pd.to_numeric(r[size_col], errors="coerce") if size_col and size_col in r else 1.0
            m = m if m == m and m > 0 else 1.0
            q = min(math.floor(equity * risk_pct * m / 100 / risk_ps),
                    math.floor(min(cash, equity / max_pos) / r["fill"]))
            if q < 1:
                continue
            sec = sector_of.get(r["ticker"], "Unknown") if sector_of else None
            if max_sector_pct and sec and sec != "Unknown":
                used = sum(p["q"] * p["fill"] for p in pos if p["sector"] == sec)
                if used + q * r["fill"] > max_sector_pct * equity:
                    continue
            cash -= q * r["fill"]
            assert cash >= -1e-6, "spent money the sleeve doesn't have"
            pos.append({"ticker": r["ticker"], "q": q, "fill": float(r["fill"]), "exit_date": r["exit_date"],
                        "exit": float(r["exit"]), "sector": sec, "date": d})
        eq.append((d, cash + sum(mark(p) for p in pos)))
    out = pd.Series(dict(eq), dtype=float)
    out.attrs["trades"] = pd.DataFrame(log)
    return out


def momentum_sleeve(closes: pd.DataFrame, capital: float, top_n=10, lookback=252, skip=21, cost_pct=0.25,
                    dp_charge=14.75, start=None, end=None, eligible=None):
    """Monthly rotation (12-1 month momentum, above 200-day average), marked to market daily."""
    c = closes.sort_index().ffill()
    sma = c.rolling(200).mean()
    mom = c.shift(skip) / c.shift(lookback) - 1
    days = c.index
    if start is not None:
        days = days[days >= pd.Timestamp(start)]
    if end is not None:
        days = days[days < pd.Timestamp(end)]
    month_end = set(c.groupby(c.index.to_period("M")).tail(1).index)
    cash, hold, eq = float(capital), {}, []
    for d in days:
        p = c.loc[d]
        if d in month_end:
            ok = (p > sma.loc[d]) & mom.loc[d].notna()
            if eligible is not None:
                ok &= eligible.loc[d].reindex(ok.index, fill_value=False) if d in eligible.index else False
            picks = list(mom.loc[d][ok].sort_values(ascending=False).head(top_n).index)
            for s in list(hold):
                if s not in picks:
                    q = hold.pop(s)
                    cash += q * p[s] * (1 - cost_pct / 200) - dp_charge
            equity = cash + sum(q * p[s] for s, q in hold.items())
            for s in picks:
                if s in hold or not (p[s] > 0):
                    continue
                q = int((equity / top_n) // p[s])
                if q >= 1 and cash >= q * p[s] * (1 + cost_pct / 200):
                    cash -= q * p[s] * (1 + cost_pct / 200)
                    hold[s] = q
        eq.append((d, cash + sum(q * p[s] for s, q in hold.items() if p[s] == p[s])))
    return pd.Series(dict(eq), dtype=float)


def combine(sleeves: dict) -> pd.Series:
    """Sum of sleeve equity curves (each already started with its own share of capital)."""
    return pd.concat(sleeves, axis=1).ffill().dropna().sum(axis=1)


def metrics(eq: pd.Series) -> dict:
    eq = eq.dropna()
    r = eq.pct_change().dropna()
    yrs = max((eq.index[-1] - eq.index[0]).days / 365.25, 0.25)
    cagr = (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1
    dd = (eq / eq.cummax() - 1).min()
    down = r[r < 0]
    ye = eq.groupby(eq.index.year).last()               # year-end to year-end (first year: from the start value)
    yearly = ye / pd.concat([pd.Series([eq.iloc[0]], index=[ye.index[0] - 1]), ye.iloc[:-1]]).to_numpy() - 1
    return {"CAGR %": round(cagr * 100, 1),
            "Sharpe": round(float(r.mean() / r.std() * np.sqrt(252)), 2) if r.std() > 0 else 0.0,
            "Sortino": round(float(r.mean() / down.std() * np.sqrt(252)), 2) if len(down) > 1 and down.std() > 0 else 0.0,
            "Max DD %": round(float(dd) * 100, 1),
            "Calmar": round(float(cagr / -dd), 2) if dd < 0 else None,
            "Worst year %": round(float(yearly.min()) * 100, 1)}


def correlation(sleeves: dict) -> pd.DataFrame:
    return pd.concat(sleeves, axis=1).ffill().pct_change().dropna().corr().round(2)
