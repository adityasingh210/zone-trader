"""Side-test v2: LOW-turnover upgrades (monthly / multi-week). Does NOT touch app.py / scan.py.

  python experiments/side_test_v2.py --daily-dir <csv dir> --watchlist watchlist_105.txt [--zone-trades zones.pkl]

Costs everywhere: 0.25% round trip + 0.05% slippage each side + Rs 14.75 DP per stock per sell.
Strategies
  BASE      current momentum sleeve: monthly, top 10 by 12-1M return, Close > 200 SMA, equal slots
  DUAL      BASE + absolute filter 12M return > 6%; empty slots -> GOLDBEES if > 200 SMA, else liquid
            (LIQUIDBEES modelled as cash earning 6%/yr - its price series does not show the daily dividend)
  RISKADJ   top 5 by (12-1M return / 6M volatility), only stocks whose price fits one slot (equity / 5)
  RISKADJ+D RISKADJ with the DUAL filter and defensive switch
  TREND     55-day-high breakout (close above previous 55-day high), next-open entry, stop = 20-day low,
            exit next open after close < previous 20-day low or close < 50 EMA; 5 slots, 1% risk
--zone-trades: a pickle of zone trades (from the main backtest, with the AI 'picked' trades) -> also prints
50/50 zones + X portfolios, i.e. the current system with its momentum half swapped.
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
from mtfscan.multi_alpha import combine, metrics, trade_sleeve  # noqa: E402

COST, SLIP, DP, LIQUID_YIELD = 0.25, 0.05, 14.75, 0.06
SIDE = COST / 200 + SLIP / 100                       # cost per buy or sell, as a fraction


def rotation(c, capital, start, end, top_n=10, score="raw", abs_filter=False, defensive=False, fit_slot=False,
             gold=None, eligible=None, offset=0):
    """Monthly rotation, marked to market daily. Returns equity series (attrs: idle cash %, sells)."""
    c = c.sort_index().ffill()
    sma = c.rolling(200).mean()
    m121 = c.shift(21) / c.shift(252) - 1
    r12 = c / c.shift(252) - 1
    vol6 = c.pct_change(fill_method=None).rolling(126).std() * np.sqrt(252)
    sc = m121 / vol6 if score == "riskadj" else m121
    g = gold.reindex(c.index).ffill() if gold is not None else None
    gsma = g.rolling(200).mean() if g is not None else None
    days = c.index[(c.index >= pd.Timestamp(start)) & (c.index < pd.Timestamp(end))]
    month_end = set(c.groupby(c.index.to_period("M")).nth(-1 - offset).index)   # offset: rebalance k days earlier
    cash, hold, gq, eq, idle, sells, gw = float(capital), {}, 0, [], [], 0, []
    prev = None
    for d in days:
        p = c.loc[d]
        if defensive and prev is not None:
            cash *= (1 + LIQUID_YIELD) ** ((d - prev).days / 365.25)
        prev = d
        if d in month_end:
            ok = (p > sma.loc[d]) & sc.loc[d].notna() & (p > 0)
            if abs_filter:
                ok &= r12.loc[d] > 0.06
            if eligible is not None:
                ok &= eligible.loc[d].reindex(ok.index, fill_value=False) if d in eligible.index else False
            equity = cash + sum(q * p[s] for s, q in hold.items()) + (gq * g.loc[d] if gq else 0)
            slot = equity / top_n
            if fit_slot:
                ok &= p <= slot
            picks = list(sc.loc[d][ok].sort_values(ascending=False).head(top_n).index)
            for s in list(hold):
                if s not in picks:
                    cash += hold.pop(s) * p[s] * (1 - SIDE) - DP
                    sells += 1
            for s in picks:
                if s not in hold:
                    q = int(slot // (p[s] * (1 + SIDE)))
                    if q >= 1 and cash >= q * p[s] * (1 + SIDE):
                        cash -= q * p[s] * (1 + SIDE)
                        hold[s] = q
            if defensive and g is not None:                 # empty slots' money: gold if in uptrend, else liquid
                want = 0
                if g.loc[d] > gsma.loc[d]:
                    want = int(max(0, (top_n - len(hold)) * slot) // (g.loc[d] * (1 + SIDE)))
                if want < gq:
                    cash += (gq - want) * g.loc[d] * (1 - SIDE) - DP
                    sells += 1
                    gq = want
                elif want > gq:
                    add = min(want - gq, int(cash // (g.loc[d] * (1 + SIDE))))
                    cash -= add * g.loc[d] * (1 + SIDE)
                    gq += add
        val = sum(q * p[s] for s, q in hold.items() if p[s] == p[s]) + (gq * g.loc[d] if gq else 0)
        eq.append((d, cash + val))
        idle.append(cash / (cash + val) if cash + val > 0 else 0)
        gw.append(gq * g.loc[d] / (cash + val) if gq and cash + val > 0 else 0)
    out = pd.Series(dict(eq), dtype=float)
    out.attrs.update(idle=float(np.mean(idle)) * 100, sells=sells, gold=float(np.mean(gw)) * 100,
                     n_hold=len(hold))
    return out


def trend_trades(df, tk):
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    hi55 = df["High"].rolling(55).max().shift(1).to_numpy()
    lo20 = df["Low"].rolling(20).min().shift(1).to_numpy()
    e50 = df["Close"].ewm(span=50, adjust=False).mean().to_numpy()
    out, i, n = [], 60, len(df)
    while i < n - 1:
        if c[i] > hi55[i]:
            f, sl = i + 1, lo20[i]
            fill = o[f] * (1 + SLIP / 100)
            if fill <= sl:
                i += 1
                continue
            j, ex = f, None
            while j < n:
                if l[j] <= sl:                                   # initial / trailing stop hit intraday
                    ex = min(o[j], sl) if j > f else sl
                    break
                if c[j] < lo20[j] or c[j] < e50[j]:
                    if j + 1 < n:
                        ex, j = o[j + 1], j + 1
                    break
                j += 1
            if ex is None:
                break                                            # still open at the end of data
            out.append({"ticker": tk, "date": df.index[f], "exit_date": df.index[j], "fill": fill, "stop_loss": sl,
                        "exit": ex * (1 - SLIP / 100), "score": 0.0, "side": "LONG", "passes_rules": True})
            i = j + 1
        else:
            i += 1
    return out


def _plain(s):
    return pd.Series(s.to_numpy(), index=s.index)


def med(fn, seeds=12):
    rows = [fn(s) for s in range(seeds)]
    return pd.DataFrame(rows).median(numeric_only=True).round(2).to_dict()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--daily-dir", required=True)
    ap.add_argument("--watchlist", default="watchlist_105.txt")
    ap.add_argument("--zone-trades")
    ap.add_argument("--capital", type=float, default=50000)
    ap.add_argument("--closes", help="optional pickle of (split-adjusted) closes; default: built from the CSVs")
    ap.add_argument("--eligible", help="optional pickle of a date x ticker bool frame (point-in-time universe)")
    a = ap.parse_args()
    tk = [x.split("#")[0].strip().replace(".NS", "") for x in Path(a.watchlist).read_text().splitlines()
          if x.split("#")[0].strip()]
    stocks = [t for t in tk if not t.endswith("BEES") and t not in ("MON100", "MAFANG")]
    data = {t: load_csv(os.path.join(a.daily_dir, f"{t}.csv")) for t in stocks
            if os.path.exists(os.path.join(a.daily_dir, f"{t}.csv"))}
    c = pd.read_pickle(a.closes)[list(data)] if a.closes else pd.DataFrame({k: v["Close"] for k, v in data.items()})
    gold = load_csv(os.path.join(a.daily_dir, "GOLDBEES.csv"))["Close"]
    elig = pd.read_pickle(a.eligible) if a.eligible else None
    trend = pd.DataFrame([x for t, d in data.items() for x in trend_trades(d, t)])
    zones = pd.read_pickle(a.zone_trades) if a.zone_trades else None
    if zones is not None:
        zones = zones[zones["ticker"].isin(data)]
    print(f"Universe {len(data)} stocks ({a.watchlist}), capital Rs {a.capital:,.0f}; trend trades {len(trend)}")

    variants = {"BASE (top10 raw)": dict(), "DUAL + gold/liquid": dict(abs_filter=True, defensive=True),
                "RISKADJ top5 fit-slot": dict(top_n=5, score="riskadj", fit_slot=True),
                "RISKADJ top5 + DUAL": dict(top_n=5, score="riskadj", fit_slot=True, abs_filter=True, defensive=True)}
    rows = []
    for per, (s, e) in {"2016-22": ("2016-01-01", "2023-01-01"), "2023-26": ("2023-01-01", "2026-11-14")}.items():
        sleeves = {}
        for name, kw in variants.items():
            for cap, tag in ((a.capital, "alone"), (a.capital / 2, "half")):
                eq = rotation(c, cap, s, e, gold=gold, eligible=elig, **kw)
                sleeves[(name, tag)] = eq
            eq = sleeves[(name, "alone")]
            rows.append({"period": per, "portfolio": name, **metrics(eq), "idle cash %": round(eq.attrs["idle"], 1),
                         "sells/yr": round(eq.attrs["sells"] / ((pd.Timestamp(e) - pd.Timestamp(s)).days / 365.25))})
        tr = trend[(trend["date"] >= s) & (trend["date"] < e)]

        def tr_eq(seed, cap):
            return trade_sleeve(tr.assign(score=np.random.default_rng(seed).random(len(tr))), c, cap, 1, 5,
                                cost_pct=COST, dp_charge=DP, start=s, end=e)
        rows.append({"period": per, "portfolio": "TREND 55d breakout", **med(lambda sd: metrics(tr_eq(sd, a.capital)))})
        if zones is not None:
            z = zones[(zones["date"] >= s) & (zones["date"] < e)]

            def z_eq(seed):
                return trade_sleeve(z.assign(score=np.random.default_rng(seed).random(len(z))), c, a.capital / 2, 1, 5,
                                    cost_pct=COST, dp_charge=DP, sells_per_trade=2, start=s, end=e)
            for name in variants:
                rows.append({"period": per, "portfolio": f"50 zones / 50 {name}",
                             **med(lambda sd: metrics(combine({"z": _plain(z_eq(sd)), "m": _plain(sleeves[(name, 'half')])})))})
            rows.append({"period": per, "portfolio": "50 zones / 50 TREND",
                         **med(lambda sd: metrics(combine({"z": _plain(z_eq(sd)), "t": _plain(tr_eq(sd + 100, a.capital / 2))})))})
        print("done", per)
    out = pd.DataFrame(rows)
    cols = ["period", "portfolio", "CAGR %", "Sharpe", "Max DD %", "Worst year %", "Calmar", "idle cash %", "sells/yr"]
    print(out[[x for x in cols if x in out]].to_string(index=False))
    return out


if __name__ == "__main__":
    main()
