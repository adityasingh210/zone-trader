"""Demand / supply zone detection (base + explosive leg-out), time-aware.

Demand zone : 1-4 small "base" candles, then a strong green candle closing above
              the base high              (patterns: RBR = continuation, DBR = reversal)
Supply zone : base, then a strong red candle closing below the base low
                                          (patterns: DBD = continuation, RBD = reversal)

Proximal line = zone edge nearest to price (base candle bodies)  -> entry
Distal line   = far edge (wicks of base + leg-out)               -> stop-loss beyond it

Every zone records WHEN it became visible (`known`), when price came back
(`touch_dates`) and when it was broken (`broken`). Backtests ask "what did the
zone look like on date t?" using only those dates, so no future data leaks in.
"""
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
import pandas as pd

from .config import Settings
from .indicators import atr


@dataclass
class Zone:
    kind: str                 # "demand" | "supply"
    tf: str                   # "D" | "W" | "M"
    pattern: str              # RBR / DBR / RBD / DBD
    proximal: float
    distal: float
    start: pd.Timestamp       # first base candle
    formed: pd.Timestamp      # leg-out candle
    known: pd.Timestamp       # date after which the zone is fully visible
    base_count: int
    legout_atr: float         # leg-out candle range in ATRs
    departure: float          # how far price ran away, in zone heights
    height_atr: float         # zone height in ATRs
    vol_ratio: float = 1.0    # leg-out volume vs 20-bar average (big players' footprint)
    dlv_ratio: float = 1.0    # leg-out delivery % vs 20-bar average delivery % (NSE data only)
    touch_dates: list = field(default_factory=list)
    broken: Optional[pd.Timestamp] = None

    @property
    def low(self):
        return min(self.proximal, self.distal)

    @property
    def high(self):
        return max(self.proximal, self.distal)

    @property
    def direction(self):
        return 1 if self.kind == "demand" else -1

    def overlaps(self, other: "Zone") -> bool:
        return self.low <= other.high and self.high >= other.low

    def touches_before(self, t) -> int:
        return sum(d < t for d in self.touch_dates)

    def alive_at(self, t, cfg: Settings) -> bool:
        """Usable for a decision made on date t (only info before t)."""
        if not self.known < t:
            return False
        if self.broken is not None and self.broken < t:
            return False
        if self.touches_before(t) > cfg.max_touches:
            return False
        return (t - self.formed).days <= cfg.lookback_days.get(self.tf, 3650)

    def quality(self, t) -> float:
        """Zone-only score (0..12): freshness, strength, time at base, departure, pattern."""
        s = {0: 3.0, 1: 1.5}.get(self.touches_before(t), 0.0)
        s += min(self.legout_atr, 3.0)
        s += {1: 2.0, 2: 1.5, 3: 1.0}.get(self.base_count, 0.5)
        s += 2.0 if self.departure >= 3 else 1.0 if self.departure >= 2 else 0.0
        s += 1.0 if self.pattern in ("DBR", "RBD") else 0.5
        s += 1.0 if self.vol_ratio >= 1.5 else 0.0                      # volume-backed move
        return round(s, 2)


def zone_candidates(df: pd.DataFrame, tf: str, cfg: Settings) -> list:
    """All zones that ever formed in df, with their touch / break history."""
    n = len(df)
    if n < cfg.atr_period + 5:
        return []
    idx = df.index
    o, h, l, c = (df[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    a = atr(df, cfg.atr_period).to_numpy()
    v = df["Volume"].to_numpy(float)
    v_avg = pd.Series(v).rolling(20, min_periods=5).mean().shift(1).to_numpy()
    if "Delivery" in df.columns:
        dp = (df["Delivery"] / df["Volume"].replace(0, np.nan)).to_numpy(float)
        dp_avg = pd.Series(dp).rolling(20, min_periods=5).mean().shift(1).to_numpy()
    else:
        dp = dp_avg = None
    rng = h - l
    body = np.abs(c - o)
    with np.errstate(divide="ignore", invalid="ignore"):
        is_base = (body <= cfg.base_body_ratio * rng) & (rng <= cfg.base_max_range_atr * a) & (rng > 0)
        is_leg = (body >= cfg.leg_body_ratio * rng) & (rng >= cfg.leg_min_range_atr * a)

    zones = []
    for lo in range(cfg.atr_period, n):           # lo = leg-out candle
        if not is_leg[lo]:
            continue
        e = lo - 1
        s = e
        while s >= 1 and is_base[s] and (e - s + 1) <= cfg.max_base_candles:
            s -= 1
        s += 1
        k = e - s + 1
        if k == 0 or k > cfg.max_base_candles or is_base[s - 1]:
            continue
        bull = c[lo] > o[lo]
        base_hi, base_lo = h[s : e + 1].max(), l[s : e + 1].min()
        body_hi = np.maximum(o[s : e + 1], c[s : e + 1]).max()
        body_lo = np.minimum(o[s : e + 1], c[s : e + 1]).min()
        if bull and c[lo] > base_hi:
            kind, prox, dist = "demand", body_hi, min(base_lo, l[lo])
        elif (not bull) and c[lo] < base_lo:
            kind, prox, dist = "supply", body_lo, max(base_hi, h[lo])
        else:
            continue
        height = abs(prox - dist)
        if height <= 0 or height > cfg.max_zone_height_atr * a[e]:
            continue

        leg_in = "R" if c[s - 1] > o[s - 1] else "D"
        pattern = f"{leg_in}B{'R' if kind == 'demand' else 'D'}"
        kn = min(n - 1, lo + cfg.departure_bars - 1)
        win = slice(lo, kn + 1)
        departure = (h[win].max() - prox) / height if kind == "demand" else (prox - l[win].min()) / height

        touches, broken, inside = [], None, False
        for j in range(lo + 1, n):
            if kind == "demand":
                hit, brk = l[j] <= prox, c[j] < dist
            else:
                hit, brk = h[j] >= prox, c[j] > dist
            if hit and not inside:
                touches.append(idx[j])
            inside = hit
            if brk:
                broken = idx[j]
                break

        vr = v[lo] / v_avg[lo] if v_avg[lo] and v_avg[lo] > 0 and not np.isnan(v_avg[lo]) else 1.0
        dr = 1.0
        if dp is not None and dp_avg[lo] and not np.isnan(dp_avg[lo]) and not np.isnan(dp[lo]) and dp_avg[lo] > 0:
            dr = float(min(dp[lo] / dp_avg[lo], 5))
        zones.append(Zone(kind, tf, pattern, float(prox), float(dist), idx[s], idx[lo], idx[kn], k,
                          float(rng[lo] / a[e]), float(departure), float(height / a[e]), float(min(vr, 10)),
                          dr, touches, broken))
    return zones


def active_zones(zones: list, t, cfg: Settings, kind: Optional[str] = None) -> list:
    """Zones alive at date t, overlapping duplicates removed (stronger kept)."""
    live = [z for z in zones if (kind is None or z.kind == kind) and z.alive_at(t, cfg)]
    live.sort(key=lambda z: z.quality(t), reverse=True)
    kept = []
    for z in live:
        if not any(z.kind == k.kind and z.overlaps(k) for k in kept):
            kept.append(z)
    return kept
