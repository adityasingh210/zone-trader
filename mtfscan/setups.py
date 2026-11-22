"""Turn one zone into a full trade setup at a given moment, using only past data.

Used by BOTH the backtest (t = moment the zone got hit in history) and the live
scan (t = now / tomorrow). Same code path = the backtest really tests what you trade.

Timeframe roles (from the profile):  low = entry TF, mid = confirmation, high = big picture
  swing    : D / W / M         intraday : 15m / 1h / 1d
"""
import pandas as pd

from .config import Settings, tf_name
from .indicators import atr, ema
from .trend import trend_at, trend_series
from .zones import active_zones, zone_candidates

ALIGN = {"UP": 1, "SIDEWAYS": 0, "DOWN": -1, "UNKNOWN": 0}

FEATURES = [
    "direction", "entry_tf_mid", "reversal_pattern", "base_count", "legout_atr", "departure",
    "height_atr", "vol_ratio", "dlv_ratio", "rr", "conf_mid", "conf_high", "mid_align", "high_align", "low_align",
    "mkt_align", "rs", "rs_known", "curve", "curve_known", "dist_atr", "atr_pct", "zone_age_days",
    "zone_quality", "minutes_from_open", "above_ema200", "ema200_dist",
]


def _ret(df, t, n):
    """% return over the last n closed bars before t."""
    if df is None:
        return None
    i = df.index.searchsorted(t) - 1
    if i - n < 0:
        return None
    c = df["Close"].to_numpy()
    return (c[i] / c[i - n] - 1) * 100


class IndexContext:
    """The market (Nifty) - only its trend and returns are needed."""

    def __init__(self, tfs: dict, cfg: Settings):
        self.tfs = tfs
        self.trend = {tf: trend_series(df) for tf, df in tfs.items()}

    def trend_at(self, tf, t):
        return trend_at(self.trend[tf], t) if tf in self.trend else "UNKNOWN"


class Market:
    """Everything known about one stock: candles on 3 TFs, zones, trend series."""

    def __init__(self, ticker: str, tfs: dict, cfg: Settings, index: IndexContext = None):
        self.ticker, self.cfg, self.tfs, self.index = ticker, cfg, tfs, index
        self.low, self.mid, self.high = cfg.tfs
        self.base = tfs[self.low]
        self.daily = self.base                          # backwards-compatible name
        self.trend = {tf: trend_series(df) for tf, df in tfs.items()}
        self.zones = {tf: zone_candidates(df, tf, cfg) for tf, df in tfs.items()}
        self.atr = atr(self.base, cfg.atr_period)
        self.ema200 = ema(self.base["Close"], 200)
        last = self.base.index[-1]
        self.next_day = last + (pd.Timedelta(minutes=1) if cfg.intraday else pd.Timedelta(days=1))

    def higher(self, tf):
        order = list(self.cfg.tfs)
        return order[order.index(tf) + 1:]

    def zones_at(self, t, tfs=None, kind=None):
        tfs = tfs or self.cfg.tfs
        return [z for tf in tfs for z in active_zones(self.zones[tf], t, self.cfg, kind)]

    def trends_at(self, t):
        return {tf: trend_at(self.trend[tf], t) for tf in self.cfg.tfs}

    def setup(self, z, t):
        """Trade plan for zone z decided at moment t. None if not possible."""
        cfg = self.cfg
        i = self.base.index.searchsorted(t) - 1          # last fully closed entry-TF bar
        if i < 50:
            return None
        price = float(self.base["Close"].iloc[i])
        a = float(self.atr.iloc[i])
        d = z.direction
        entry = z.proximal
        sl = z.distal - d * cfg.sl_buffer_atr * a
        sl = min(sl, entry - cfg.min_sl_atr * a) if d == 1 else max(sl, entry + cfg.min_sl_atr * a)
        risk = d * (entry - sl)
        if risk <= 0:
            return None

        live = self.zones_at(t)
        if d == 1:
            opp = sorted((x for x in live if x.kind == "supply" and x.proximal > entry + risk), key=lambda x: x.proximal)
        else:
            opp = sorted((x for x in live if x.kind == "demand" and x.proximal < entry - risk), key=lambda x: -x.proximal)
        if opp:
            target, t_src = opp[0].proximal, f"{tf_name(cfg, opp[0].tf)} {opp[0].kind} zone"
        else:
            target, t_src = entry + d * cfg.default_rr * risk, f"no opposite zone -> {cfg.default_rr:g}R"
        if d * (target - entry) / risk > cfg.max_target_rr:
            target, t_src = entry + d * cfg.max_target_rr * risk, f"{t_src}, capped at {cfg.max_target_rr:g}R"
        rr = d * (target - entry) / risk

        conf = sorted({h for h in self.higher(z.tf) for hz in live if hz.tf == h and hz.kind == z.kind and hz.overlaps(z)},
                      key=list(cfg.tfs).index)
        tr = self.trends_at(t)
        mid_al, high_al, low_al = (d * ALIGN[tr[x]] for x in (self.mid, self.high, self.low))
        mkt_tr = self.index.trend_at(self.mid, t) if self.index else "UNKNOWN"
        mkt_al = d * ALIGN[mkt_tr]

        r_s, r_i = _ret(self.tfs.get(cfg.rs_tf), t, cfg.rs_bars), _ret(self.index.tfs.get(cfg.rs_tf) if self.index else None, t, cfg.rs_bars)
        rs = None if r_s is None or r_i is None else r_s - r_i

        # "Curve": where price sits between mid/high-TF demand below and supply above (0 cheap .. 1 expensive)
        htf = [x for x in live if x.tf in (self.mid, self.high)]
        dem = [x for x in htf if x.kind == "demand" and x.proximal <= price]
        sup = [x for x in htf if x.kind == "supply" and x.proximal >= price]
        curve = None
        if dem and sup:
            lo = max(dem, key=lambda x: x.proximal).distal
            hi = min(sup, key=lambda x: x.proximal).proximal
            curve = round((price - lo) / (hi - lo), 2) if hi > lo else None
        curve_fav = None if curve is None else (curve if d == 1 else 1 - curve)   # 0 = best location

        dist_pct = max(0.0, d * (price - entry) / price * 100)
        q = z.quality(t)
        e200 = float(self.ema200.iloc[i])
        above200 = (price > e200) if i >= 200 else None
        e200_dist = (price / e200 - 1) * 100 if i >= 200 else 0.0
        mins = 0
        if cfg.intraday:
            mins = int((t - t.normalize() - pd.Timedelta(hours=9, minutes=15)).total_seconds() // 60)

        # ---------------- rule score with plain-language reasons ----------------
        side = "buy" if d == 1 else "sell"
        N = lambda x: tf_name(cfg, x)
        reasons = [(f"{N(z.tf)} {z.kind} zone ({z.pattern}), quality {q}/12"
                    + (", volume ke saath bana" if z.vol_ratio >= 1.5 else ""), q)]
        if self.mid in conf:
            reasons.append((f"{N(self.mid)} zone ke andar bhi hai (strong confluence)", 3.0))
        if self.high in conf:
            reasons.append((f"{N(self.high)} zone ke andar bhi hai (bahut strong)", 2.0))
        reasons.append((f"{N(self.mid)} trend {tr[self.mid]}", {1: 2.0, 0: 0.0, -1: -3.0}[mid_al]))
        reasons.append((f"{N(self.high)} trend {tr[self.high]}", {1: 1.0, 0: 0.0, -1: -2.0}[high_al]))
        if self.index:
            reasons.append((f"Market (Nifty) {N(self.mid)} trend {mkt_tr}", {1: 1.5, 0: 0.0, -1: -2.0}[mkt_al]))
        if above200 is not None:
            ok200 = (price > e200) if d == 1 else (price < e200)
            reasons.append((f"Stock 200-EMA ke {'upar' if price > e200 else 'neeche'} (lambi trend)", 1.0 if ok200 else -1.0))
        if rs is not None:
            better = d * rs > 0
            reasons.append((f"Nifty se {'zyada' if rs > 0 else 'kam'} strong ({rs:+.1f}% pichhle {cfg.rs_bars} {N(cfg.rs_tf)} bars)",
                            1.0 if better else -1.0))
        reasons.append((f"Reward:Risk {rr:.1f}", 2.0 if rr >= 3 else 1.0 if rr >= 2 else -2.0))
        if curve_fav is not None:
            pts = 1.5 if curve_fav <= 0.33 else -1.5 if curve_fav >= 0.66 else 0.0
            if d == 1:
                where = "sasta (neeche)" if curve_fav <= 0.33 else "mehenga (upar)" if curve_fav >= 0.66 else "beech mein"
            else:
                where = "upar (sell ke liye achha)" if curve_fav <= 0.33 else "neeche (sell ke liye bura)" if curve_fav >= 0.66 else "beech mein"
            reasons.append((f"{N(self.mid)} range mein price {where}", pts))
        score = round(sum(p for _, p in reasons), 1)

        rejects = []
        if rr < cfg.min_rr:
            rejects.append(f"R:R {rr:.1f} < {cfg.min_rr:g}")
        if cfg.require_htf_alignment and mid_al == -1:
            rejects.append(f"{N(self.mid)} trend against the {side}")
        if curve_fav is not None and curve_fav > cfg.max_curve:
            rejects.append("price range ke mehenge hisse mein")
        if risk / entry * 100 < cfg.min_risk_pct:
            rejects.append(f"SL bahut paas ({risk / entry * 100:.1f}%) - charges profit kha jayenge")
        if cfg.only_fresh_zones and z.touches_before(t) > 0:
            rejects.append("zone already tested")
        if cfg.require_market_ok and mkt_al == -1:
            rejects.append("market (Nifty) trade ke ulta")
        if cfg.require_above_ema200 and above200 is not None and (d * (price - e200) < 0):
            rejects.append("stock 200-EMA ke galat side")
        if cfg.intraday:
            hh, mm = map(int, cfg.no_entry_after.split(":"))
            if t.time() > pd.Timestamp(hour=hh, minute=mm, year=2000, month=1, day=1).time():
                rejects.append(f"after {cfg.no_entry_after} - din khatam hone wala")

        feats = {
            "direction": d, "entry_tf_mid": int(z.tf == self.mid), "reversal_pattern": int(z.pattern in ("DBR", "RBD")),
            "base_count": z.base_count, "legout_atr": min(z.legout_atr, 5), "departure": min(z.departure, 10),
            "height_atr": z.height_atr, "vol_ratio": z.vol_ratio, "dlv_ratio": z.dlv_ratio, "rr": min(rr, 10),
            "conf_mid": int(self.mid in conf), "conf_high": int(self.high in conf),
            "mid_align": mid_al, "high_align": high_al, "low_align": low_al, "mkt_align": mkt_al,
            "rs": 0.0 if rs is None else max(-30, min(30, d * rs)), "rs_known": int(rs is not None),
            "curve": 0.5 if curve_fav is None else curve_fav, "curve_known": int(curve_fav is not None),
            "dist_atr": min(abs(price - entry) / a, 20), "atr_pct": a / price * 100,
            "zone_age_days": min((t - z.formed).total_seconds() / 86400, 2000), "zone_quality": q,
            "minutes_from_open": mins,
            "above_ema200": 0 if above200 is None else int(above200 if d == 1 else not above200),
            "ema200_dist": max(-50, min(50, d * e200_dist)),
        }
        return {
            "ticker": self.ticker, "date": t, "zone": z, "direction": d, "side": "LONG" if d == 1 else "SHORT",
            "entry_tf": N(z.tf), "pattern": z.pattern, "zone_from": z.start,
            "price": round(price, 2), "atr": a, "entry": round(entry, 2), "stop_loss": round(sl, 2),
            "target": round(target, 2), "target_from": t_src, "rr": round(rr, 2), "risk": risk,
            "dist_pct": round(dist_pct, 2), "confluence": "+".join(N(c) for c in conf) or "-",
            "trend_mid": tr[self.mid], "trend_high": tr[self.high], "trend_low": tr[self.low],
            "market_trend": mkt_tr, "rs": None if rs is None else round(rs, 1), "curve": curve,
            "score": score, "reasons": reasons, "passes_rules": not rejects, "reject_reason": "; ".join(rejects),
            "features": feats,
        }
