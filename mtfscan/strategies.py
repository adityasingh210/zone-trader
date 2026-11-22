"""Other well-known technical strategies, written so they can be backtested honestly
(signal on day i's CLOSE -> trade from day i+1, nothing from the future).

  rsi2      : buy short, sharp dips in long-term uptrends (Connors RSI-2). Classic high win-rate style.
  breakout  : buy a close at a new 52-week high with volume; ride the trend, exit on a close below EMA20.
  pullback  : in a clean uptrend (EMA20 > EMA50 > EMA200) buy a pullback to EMA20 that closes back above it.
  momentum  : (portfolio, see momentum_portfolio) every month hold the strongest stocks of the last 6 months.

Each event strategy returns trades in the same format as backtest.backtest_market, so the same
statistics and rupee simulator work for all of them. Every trade has a stop-loss (needed for sizing).
"""
import numpy as np
import pandas as pd

from .indicators import atr, ema, rsi


def _arrays(df):
    return (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))


def _trade(ticker, strat, idx, f, j, fill, sl, exit_px, outcome, cost_pct, score=0.0, rr=np.nan):
    risk = fill - sl
    r = (exit_px - fill - cost_pct / 100 * fill) / risk
    return {"ticker": ticker, "strategy": strat, "date": idx[f], "exit_date": idx[j], "side": "LONG",
            "fill": round(fill, 2), "stop_loss": round(sl, 2), "target": np.nan, "exit": round(float(exit_px), 2),
            "outcome": outcome, "r": round(float(r), 3), "win": int(r > 0), "hold_days": int((idx[j] - idx[f]).days), "hold_minutes": int((idx[j] - idx[f]).total_seconds() // 60),
            "hold_bars": int(j - f), "score": score, "passes_rules": True, "rr": rr}


def rsi2(df, ticker, cost_pct=0.25, rsi_max=10.0, sl_atr=3.0, max_bars=10):
    """Entry next open after RSI(2) < rsi_max with close > SMA200. Exit at the first close above SMA5,
    or stop-loss (sl_atr x ATR below entry), or after max_bars."""
    o, h, l, c = _arrays(df)
    idx, n = df.index, len(df)
    close = df["Close"]
    sma200, sma5 = close.rolling(200).mean().to_numpy(), close.rolling(5).mean().to_numpy()
    r2, a = rsi(close, 2).to_numpy(), atr(df).to_numpy()
    out, i = [], 200
    while i < n - 1:
        if c[i] > sma200[i] and r2[i] < rsi_max:
            f = i + 1
            fill = o[f]
            sl = fill - sl_atr * a[i]
            j_end = min(n - 1, f + max_bars)
            exit_px, outcome, j = c[j_end], "TIME", j_end
            for j in range(f, j_end + 1):
                if l[j] <= sl:
                    exit_px, outcome = (o[j] if (o[j] <= sl and j > f) else sl), "SL"
                    break
                if c[j] > sma5[j]:
                    exit_px, outcome = c[j], "EXIT"
                    break
            else:
                j = j_end
            if j_end == n - 1 and outcome == "TIME":
                break                                   # not finished yet
            out.append(_trade(ticker, "rsi2", idx, f, j, fill, sl, exit_px, outcome, cost_pct, score=-r2[i]))
            i = j + 1
            continue
        i += 1
    return out


def breakout(df, ticker, cost_pct=0.25, sl_atr=2.0, vol_mult=1.5, max_bars=120):
    o, h, l, c = _arrays(df)
    idx, n = df.index, len(df)
    close, vol = df["Close"], df["Volume"]
    hi252 = close.rolling(252).max().to_numpy()
    vavg = vol.rolling(20).mean().shift(1).to_numpy()
    e20, a = ema(close, 20).to_numpy(), atr(df).to_numpy()
    v = vol.to_numpy(float)
    out, i = [], 252
    while i < n - 1:
        if c[i] >= hi252[i] and v[i] > vol_mult * vavg[i] and c[i] > o[i]:
            f = i + 1
            fill = o[f]
            sl = fill - sl_atr * a[i]
            j_end = min(n - 1, f + max_bars)
            exit_px, outcome = c[j_end], "TIME"
            for j in range(f, j_end + 1):
                if l[j] <= sl:
                    exit_px, outcome = (o[j] if (o[j] <= sl and j > f) else sl), "SL"
                    break
                if j > f and c[j] < e20[j]:
                    exit_px, outcome = c[j], "EXIT"
                    break
            else:
                j = j_end
            if j_end == n - 1 and outcome == "TIME":
                break
            out.append(_trade(ticker, "breakout", idx, f, j, fill, sl, exit_px, outcome, cost_pct, score=v[i] / vavg[i]))
            i = j + 1
            continue
        i += 1
    return out


def pullback(df, ticker, cost_pct=0.25, sl_atr=1.5, target_r=2.0, max_bars=30):
    o, h, l, c = _arrays(df)
    idx, n = df.index, len(df)
    close = df["Close"]
    e20, e50, e200 = (ema(close, k).to_numpy() for k in (20, 50, 200))
    a = atr(df).to_numpy()
    out, i = [], 200
    while i < n - 1:
        if e20[i] > e50[i] > e200[i] and l[i] <= e20[i] < c[i] and c[i] > o[i]:
            f = i + 1
            fill = o[f]
            sl = min(l[i], fill - sl_atr * a[i])
            tgt = fill + target_r * (fill - sl)
            j_end = min(n - 1, f + max_bars)
            exit_px, outcome = c[j_end], "TIME"
            for j in range(f, j_end + 1):
                if l[j] <= sl:
                    exit_px, outcome = (o[j] if (o[j] <= sl and j > f) else sl), "SL"
                    break
                if j > f and h[j] >= tgt:
                    exit_px, outcome = (o[j] if o[j] >= tgt else tgt), "TARGET"
                    break
            else:
                j = j_end
            if j_end == n - 1 and outcome == "TIME":
                break
            out.append(_trade(ticker, "pullback", idx, f, j, fill, sl, exit_px, outcome, cost_pct, rr=target_r))
            i = j + 1
            continue
        i += 1
    return out


EVENT_STRATEGIES = {"rsi2": rsi2, "breakout": breakout, "pullback": pullback}


def momentum_portfolio(closes: pd.DataFrame, capital, top_n=5, lookback=126, skip=21, cost_pct=0.25,
                       dp_charge=14.75, start=None, end=None, trend_filter=None, eligible=None):
    """Monthly rotation: at each month end buy the top_n stocks by return over `lookback` days
    (ignoring the most recent `skip` days), only stocks above their 200-day average.
    Equal rupees per stock, whole shares, charges on every buy/sell. Returns monthly P&L series."""
    closes = closes.sort_index().ffill()          # a missing day keeps the last known price
    sma200 = closes.rolling(200).mean()
    mom = closes.shift(skip) / closes.shift(lookback) - 1
    month_ends = closes.groupby(closes.index.to_period("M")).tail(1).index
    if start is not None:
        month_ends = month_ends[month_ends >= pd.Timestamp(start)]
    if end is not None:
        month_ends = month_ends[month_ends < pd.Timestamp(end)]
    cash, holdings, eq_hist = capital, {}, []
    for k, d in enumerate(month_ends):
        px = closes.loc[d]
        # value + sell everything not in the new list
        ok = (px > sma200.loc[d]) & mom.loc[d].notna()
        if eligible is not None:                       # point-in-time universe (no future knowledge)
            ok &= eligible.loc[d].reindex(ok.index, fill_value=False)
        if trend_filter is not None and not trend_filter.get(d, True):
            ok[:] = False
        picks = list(mom.loc[d][ok].sort_values(ascending=False).head(top_n).index)
        for s in list(holdings):
            if s not in picks:
                q = holdings.pop(s)
                cash += q * px[s] * (1 - cost_pct / 200) - dp_charge
        equity = cash + sum(q * px[s] for s, q in holdings.items())
        per = equity / top_n
        for s in picks:
            if s in holdings or np.isnan(px[s]):
                continue
            q = int(per // px[s])
            if q >= 1 and cash >= q * px[s]:
                cash -= q * px[s] * (1 + cost_pct / 200)
                holdings[s] = q
        equity = cash + sum(q * px[s] for s, q in holdings.items())
        eq_hist.append((d, equity))
    eq = pd.Series(dict(eq_hist))
    return eq


def liquid_universe(closes: pd.DataFrame, traded_value: pd.DataFrame, top=500, window=126, min_price=30.0):
    """For every day: True for the `top` stocks by median traded value over the PAST `window` days.
    Uses only data up to that day -> no survivorship from 'what is big today'."""
    med = traded_value.rolling(window, min_periods=int(window * 0.6)).median()
    rank = med.rank(axis=1, ascending=False)
    return (rank <= top) & (closes > min_price)
