import numpy as np
import pandas as pd


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Wilder's Average True Range."""
    prev_close = df["Close"].shift(1)
    tr = pd.concat(
        [df["High"] - df["Low"], (df["High"] - prev_close).abs(), (df["Low"] - prev_close).abs()],
        axis=1,
    ).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False, min_periods=1).mean()


def ema(s: pd.Series, n: int) -> pd.Series:
    return s.ewm(span=n, adjust=False).mean()


def swing_points(df: pd.DataFrame, k: int = 2):
    """Fractal swing highs/lows: bar higher/lower than k bars on each side."""
    h, l = df["High"].to_numpy(), df["Low"].to_numpy()
    highs, lows = [], []
    for i in range(k, len(df) - k):
        if h[i] == np.max(h[i - k : i + k + 1]):
            highs.append((i, h[i]))
        if l[i] == np.min(l[i - k : i + k + 1]):
            lows.append((i, l[i]))
    return highs, lows


def rsi(close: pd.Series, n: int = 14) -> pd.Series:
    """Wilder's RSI: >70 overbought (bahut chadh gaya), <30 oversold (bahut gir gaya)."""
    d = close.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))
