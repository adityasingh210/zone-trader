"""Today's picks for the two strategies that passed the honest tests (point-in-time universe, charges, 2023-26 unseen):

  MOMENTUM  (monthly)  : hold the 10 strongest stocks of the last 12 months (skipping the latest month),
                         only stocks above their 200-day average. Re-check once a month (last trading days).
                         Tested: ~15% (2018-22) and ~27% (2023-26) a year, but falls of 48-61% happened.
  BREAKOUT  (daily)    : close at a new 52-week high, on 1.5x average volume, green candle -> buy next day.
                         Stop-loss 2 ATR below, exit on a CLOSE below EMA20. ~34% wins, +0.09..+0.17R per trade.
"""
import math

import pandas as pd

from .indicators import atr, ema


def momentum_picks(dailies: dict, capital: float, top_n=10, lookback=252, skip=21, dp_charge=14.75):
    rows = []
    for t, d in dailies.items():
        c = d["Close"]
        if len(c) < lookback + 5:
            continue
        sma200 = c.rolling(200).mean().iloc[-1]
        px = float(c.iloc[-1])
        if px <= sma200:
            continue
        mom = c.iloc[-1 - skip] / c.iloc[-1 - lookback] - 1
        rows.append({"ticker": t, "price": round(px, 2), "momentum_pct": round(mom * 100, 1),
                     "above_200dma_pct": round((px / sma200 - 1) * 100, 1)})
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows).sort_values("momentum_pct", ascending=False).head(top_n).reset_index(drop=True)
    per = capital / top_n
    df["shares"] = [max(0, math.floor(per / p)) for p in df["price"]]
    df["amount"] = (df["shares"] * df["price"]).round()
    df["rank"] = range(1, len(df) + 1)
    return df


def rebalance_info(last_date: pd.Timestamp):
    """Momentum is re-checked in the last 3 trading days of a month."""
    month_end = (last_date + pd.offsets.BMonthEnd(0)).normalize()
    days_left = len(pd.bdate_range(last_date.normalize(), month_end)) - 1
    return {"month_end": month_end, "rebalance_now": days_left <= 2, "days_left": days_left}


def breakout_signals(dailies: dict, vol_mult=1.5, sl_atr=2.0):
    out = []
    for t, d in dailies.items():
        if len(d) < 260:
            continue
        c, o, v = d["Close"], d["Open"], d["Volume"]
        hi252 = c.rolling(252).max().iloc[-1]
        vavg = v.rolling(20).mean().shift(1).iloc[-1]
        if c.iloc[-1] >= hi252 and v.iloc[-1] > vol_mult * vavg and c.iloc[-1] > o.iloc[-1]:
            a = float(atr(d).iloc[-1])
            px = float(c.iloc[-1])
            out.append({"ticker": t, "close": round(px, 2), "stop_loss": round(px - sl_atr * a, 2),
                        "ema20": round(float(ema(c, 20).iloc[-1]), 2), "volume_x": round(float(v.iloc[-1] / vavg), 1)})
    return pd.DataFrame(out)


def breakout_exits(dailies: dict, holdings: list):
    """For stocks you hold from a breakout: sell if the last close is below EMA20."""
    res = []
    for t in holdings:
        d = dailies.get(t)
        if d is None:
            continue
        e20 = float(ema(d["Close"], 20).iloc[-1])
        res.append({"ticker": t, "close": round(float(d["Close"].iloc[-1]), 2), "ema20": round(e20, 2),
                    "action": "BECHO (close EMA20 ke neeche)" if d["Close"].iloc[-1] < e20 else "Rakho"})
    return pd.DataFrame(res)
