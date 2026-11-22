"""Trend on one timeframe from 4 votes (each +1 bullish / -1 bearish):
  1. EMA fast above EMA slow      2. close above EMA slow
  3. EMA slow rising (5 bars)     4. structure: higher-high + higher-low (+1) / lower-high + lower-low (-1)
Score >= 2 -> UP, <= -2 -> DOWN, else SIDEWAYS.
Computed as a series so a backtest can ask "what was the trend on date t?".
Swing points are only counted once confirmed (k bars later) -> no lookahead.
"""
import numpy as np
import pandas as pd

from .indicators import ema


def trend_series(df: pd.DataFrame, k: int = 2) -> pd.DataFrame:
    n = len(df)
    c = df["Close"]
    fast, slow = 20, 50          # fixed (choosing them from data length would leak the future)
    ef, es = ema(c, fast), ema(c, slow)
    v1 = np.where(ef > es, 1, -1)
    v2 = np.where(c > es, 1, -1)
    v3 = np.where(es > es.shift(5), 1, -1)

    h, l = df["High"].to_numpy(), df["Low"].to_numpy()
    struct = np.zeros(n, dtype=int)
    highs, lows = [], []
    for i in range(n):
        j = i - k                      # bar j becomes a confirmed swing at bar i
        if j >= k:
            if h[j] == h[j - k : i + 1].max():
                highs.append(h[j])
            if l[j] == l[j - k : i + 1].min():
                lows.append(l[j])
        if len(highs) >= 2 and len(lows) >= 2:
            if highs[-1] > highs[-2] and lows[-1] > lows[-2]:
                struct[i] = 1
            elif highs[-1] < highs[-2] and lows[-1] < lows[-2]:
                struct[i] = -1

    score = v1 + v2 + v3 + struct
    label = np.where(score >= 2, "UP", np.where(score <= -2, "DOWN", "SIDEWAYS")).astype(object)
    label[: min(n, slow)] = "UNKNOWN"
    return pd.DataFrame({"score": score, "label": label}, index=df.index)


def trend_at(ts: pd.DataFrame, t) -> str:
    """Trend from bars that closed before date t."""
    i = ts.index.searchsorted(t) - 1
    return "UNKNOWN" if i < 0 else ts["label"].iloc[i]
