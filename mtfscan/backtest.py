"""Historical simulation: what would have happened on every fresh zone in the past.

For each zone on an entry timeframe (demand = long, supply = short):
 1. wait until the zone is fully formed (`known`)
 2. first time price comes back to the proximal line -> limit order fills
    (gap through the line fills at the open, like a real limit order)
 3. build the setup with ONLY data before that moment (same code as live scan)
 4. walk forward: stop-loss first, then target, else exit after max_hold_bars
    (SL and target in the same candle -> assume SL: conservative)
    intraday: forced square-off at the last candle of the same day
 5. subtract round-trip costs
Every trade is stored with its features so the AI model can learn from it.
"""
import numpy as np
import pandas as pd

from .setups import Market


def simulate(o, h, l, c, f, d, entry, sl, tgt, last, be_r=0.0, part_r=0.0, part_frac=0.5, atr=None, trail_k=0.0):
    """Fill at bar f (limit at entry), then walk to `last`.
    Optional trade management (changes take effect from the NEXT candle - conservative):
      be_r   : once price moves be_r x risk in our favour, stop-loss moves to entry (breakeven)
      part_r : once price moves part_r x risk in our favour, book part_frac of the position there
               and move the stop on the rest to entry
    Returns (fill, effective_exit_px, outcome, j_exit). outcome None = time exit at close of `last`."""
    fill = min(o[f], entry) if d == 1 else max(o[f], entry)
    risk = abs(entry - sl) or 1e-9
    cur_sl, booked, booked_px, moved = sl, 0.0, 0.0, False
    blend = lambda px: booked * booked_px + (1 - booked) * px
    for j in range(f, last + 1):
        stop_hit = (l[j] <= cur_sl) if d == 1 else (h[j] >= cur_sl)
        if stop_hit:
            gap = (o[j] <= cur_sl) if d == 1 else (o[j] >= cur_sl)
            exit_px = o[j] if (gap and j > f) else cur_sl
            if j == f and ((d == 1 and fill <= cur_sl) or (d == -1 and fill >= cur_sl)):
                exit_px = fill
            return fill, blend(exit_px), ("BE" if moved else "SL"), j
        if j > f and ((h[j] >= tgt) if d == 1 else (l[j] <= tgt)):
            gap = (o[j] >= tgt) if d == 1 else (o[j] <= tgt)
            return fill, blend(o[j] if gap else tgt), "TARGET", j
        if j > f:
            fav = d * ((h[j] if d == 1 else l[j]) - entry) / risk
            if part_r and booked == 0 and fav >= part_r:
                booked, booked_px = part_frac, entry + d * part_r * risk
                cur_sl, moved = fill, True
            elif be_r and not moved and fav >= be_r:
                cur_sl, moved = fill, True
            if trail_k and moved and atr is not None:      # trail the rest: k x ATR behind the best price
                trail = (h[j] - trail_k * atr[j]) if d == 1 else (l[j] + trail_k * atr[j])
                cur_sl = max(cur_sl, trail) if d == 1 else min(cur_sl, trail)
    return fill, blend(c[last]), None, last


def backtest_market(mkt: Market) -> list:
    cfg = mkt.cfg
    b = mkt.base
    idx = b.index
    o, h, l, c = (b[k].to_numpy(float) for k in ("Open", "High", "Low", "Close"))
    n = len(b)
    day = idx.normalize().to_numpy()
    if cfg.intraday:                       # last bar index of each session
        last_of_day = pd.Series(np.arange(n)).groupby(day).transform("max").to_numpy()
    trades = []
    trail_k = getattr(cfg, "trail_atr", 0.0)
    atr = None
    if trail_k:
        pc = np.roll(c, 1); pc[0] = c[0]
        tr_ = np.maximum(h - l, np.maximum(abs(h - pc), abs(l - pc)))
        atr = pd.Series(tr_).ewm(alpha=1 / 14, adjust=False).mean().to_numpy()

    for tf in cfg.entry_timeframes:
        for z in mkt.zones[tf]:
            start = idx.searchsorted(z.known, side="right")
            if start >= n or z.touches_before(idx[start]) > 0:
                continue                                   # tested before it was even visible
            d = z.direction
            hit = (l[start:] <= z.proximal) if d == 1 else (h[start:] >= z.proximal)
            if not hit.any():
                continue
            f = start + int(np.argmax(hit))
            last = f + cfg.max_hold_bars
            if cfg.intraday:
                last = min(last, last_of_day[f])
                if last_of_day[f] == n - 1 and day[f] == day[-1]:
                    continue                               # today's session not finished yet
            elif last > n - 1:
                continue                                   # result not fully known yet -> skip
            t = idx[f]
            s = mkt.setup(z, t)
            if s is None:
                continue
            entry, sl, tgt = s["entry"], s["stop_loss"], s["target"]
            if s["risk"] <= 0:
                continue
            if (d == 1 and o[f] <= sl) or (d == -1 and o[f] >= sl):
                continue          # opened beyond the stop-loss: zone already broken, live scan drops these too
            fill, exit_px, outcome, j_exit = simulate(o, h, l, c, f, d, entry, sl, tgt, last,
                                                     cfg.be_trigger_r, cfg.partial_r, cfg.partial_frac, atr, trail_k)
            if outcome is None:
                outcome = "SQUAREOFF" if (cfg.intraday and last == last_of_day[f]) else "TIME"

            risk = s["risk"]          # position was sized on the PLANNED risk (entry - SL), so R uses it too
            cost = cfg.cost_pct / 100 * fill
            r_mult = (d * (exit_px - fill) - cost) / risk
            held = idx[j_exit] - t
            trades.append({
                "ticker": mkt.ticker, "date": t, "exit_date": idx[j_exit], "side": s["side"],
                "entry_tf": s["entry_tf"], "pattern": s["pattern"], "fill": round(fill, 2),
                "stop_loss": sl, "target": tgt, "exit": round(float(exit_px), 2), "outcome": outcome,
                "r": round(float(r_mult), 3), "ret_pct": round(float((d * (exit_px - fill) - cost) / fill * 100), 2),
                "hold_days": int(held.days), "hold_minutes": int(held.total_seconds() // 60),
                "hold_bars": int(j_exit - f), "win": int(r_mult > 0), "score": s["score"],
                "passes_rules": s["passes_rules"], **s["features"],
            })
    return trades


def summarize(trades: pd.DataFrame) -> dict:
    """Performance numbers a trader actually needs."""
    if trades.empty:
        return {"trades": 0}
    t = trades.sort_values("exit_date")
    r = t["r"]
    wins, losses = r[r > 0], r[r <= 0]
    eq = r.cumsum()
    dd = (eq - eq.cummax()).min()
    w_hold = t.loc[r > 0, "hold_days"]
    return {
        "trades": int(len(t)),
        "win_rate": round(float((r > 0).mean() * 100), 1),
        "avg_r": round(float(r.mean()), 3),
        "total_r": round(float(r.sum()), 1),
        "profit_factor": round(float(wins.sum() / -losses.sum()), 2) if len(losses) and losses.sum() < 0 else None,
        "max_drawdown_r": round(float(dd), 1),
        "avg_win_r": round(float(wins.mean()), 2) if len(wins) else None,
        "avg_loss_r": round(float(losses.mean()), 2) if len(losses) else None,
        "median_hold_days_winners": float(w_hold.median()) if len(w_hold) else None,
        "median_hold_minutes_winners": float(t.loc[r > 0, "hold_minutes"].median()) if len(wins) else None,
        "pct_target": round(float((t["outcome"] == "TARGET").mean() * 100), 1),
        "pct_sl": round(float((t["outcome"] == "SL").mean() * 100), 1),
        "pct_time": round(float(t["outcome"].isin(["TIME", "SQUAREOFF"]).mean() * 100), 1),
    }
