"""Final call for each stock: BUY / BUY LIMIT / SHORT (intraday) / WAIT / SELL-AVOID / NO TRADE.

Steps for every fresh zone near today's price:
 1. build the setup (entry, SL, target, rule score, reasons)       -> setups.py
 2. probability of profit: AI model, else historical win rate        -> model.py
 3. expectancy in R = p x (reward - cost) - (1 - p) x (1 + cost)
 4. holding time = how long similar past winners took               -> backtest trades
 5. pick the best long and best short; apply thresholds; explain
"""
import math

import pandas as pd

from .model import historical_avg_r, historical_rate
from .setups import Market


def _hold_estimate(trades: pd.DataFrame, ticker, side, tf, intraday):
    """How long similar past WINNING trades took (days for swing, minutes for intraday)."""
    if trades.empty:
        return None
    col, unit = ("hold_minutes", "min") if intraday else ("hold_days", "din")
    w = trades[(trades["win"] == 1) & (trades["side"] == side)]
    for subset, label in ((w[(w["ticker"] == ticker) & (w["entry_tf"] == tf)], "is stock ke"),
                          (w[w["entry_tf"] == tf], "sab stocks ke")):
        if len(subset) >= 5:
            q = subset[col].quantile([0.25, 0.5, 0.75])
            return {"median": int(q[0.5]), "low": int(q[0.25]), "high": int(q[0.75]),
                    "n": int(len(subset)), "basis": label, "unit": unit}
    return None


def first_touch(base: pd.DataFrame, z):
    """First entry-TF bar after the zone became visible that reached its entry line (same rule as the backtest).
    z.touch_dates is on the zone's own TF: a weekly touch is stamped with Friday, so on Mon-Thu it looks like
    it has not happened yet and an already-tested zone would pass as fresh."""
    after = base.iloc[base.index.searchsorted(z.known, side="right"):]
    hit = after["Low"] <= z.proximal if z.direction == 1 else after["High"] >= z.proximal
    return hit.index[hit.to_numpy().argmax()] if hit.any() else None


def evaluate_live(mkt: Market, model, trades: pd.DataFrame) -> list:
    cfg = mkt.cfg
    t = mkt.next_day
    live = getattr(mkt, "live", None)
    last_low = float(mkt.base["Low"].iloc[-1])
    last_high = float(mkt.base["High"].iloc[-1])
    if live:                                   # market open: today's moves decide "in zone / near"
        last_low, last_high = live["low"], live["high"]
    plans = []
    today = mkt.base.index[-1]
    for tf in cfg.entry_timeframes:
        for z in mkt.zones_at(t, tfs=(tf,)):
            tb = z.touches_before(t)
            first = first_touch(mkt.base, z)
            if tb == 1 and z.touch_dates[0] == today:
                t_eval = today               # first touch is today = same moment the backtest "fills"
            elif cfg.only_fresh_zones and (tb > 0 or (first is not None and first < today)):
                continue
            elif first == today:
                t_eval = today               # weekly zone first touched today
            else:
                t_eval = t
            s = mkt.setup(z, t_eval)
            if s is None or s["risk"] <= 0 or s["dist_pct"] > cfg.max_distance_pct:
                continue
            d = s["direction"]
            p_ai = model.predict(s["features"]) if model else None
            gate = cfg.use_ai_gate and model is not None and model.gbm is not None
            ai_ok = model.gate_ok(s["features"]) if gate else True
            size_mult = 1.0
            if gate:
                p_ai = model.gate_prob(s["features"])
                if getattr(cfg, "use_ai_size", False):
                    size_mult = model.size_mult(s["features"])
            hist_src = model.picked_oos if gate else trades       # honest walk-forward stats of AI-picked trades
            p_hist, n_hist = historical_rate(hist_src, s["side"], rr=s["rr"])
            p_stock, n_stock = historical_rate(trades, s["side"], mkt.ticker)
            p = p_ai if (cfg.use_ai_probability and p_ai is not None) else p_hist
            # expectancy = what similar past trades actually earned on average (already after % costs)
            exp_r, _ = historical_avg_r(hist_src, s["side"], rr=s["rr"])
            if cfg.use_ai_probability and p_ai is not None:
                cost_r = cfg.cost_pct / 100 * s["entry"] / s["risk"]
                exp_r = p * (s["rr"] - cost_r) - (1 - p) * (1 + cost_r)

            if live:
                px = live["price"]
                if (d == 1 and px <= s["stop_loss"]) or (d == -1 and px >= s["stop_loss"]):
                    continue                     # already through the stop-loss today -> zone failed
                s["dist_pct"] = round(max(0.0, d * (px - s["entry"]) / px * 100), 2)
                s["price"] = round(px, 2)
            touching = (last_low <= s["entry"]) if d == 1 else (last_high >= s["entry"])
            now_px = live["price"] if live else float(mkt.base["Close"].iloc[-1])
            if touching and d * (now_px - s["entry"]) > 0.25 * s["risk"]:
                touching = False         # touched earlier today but already ran away: don't chase, use a limit order
            status = "IN ZONE" if touching else "NEAR" if s["dist_pct"] <= cfg.near_pct else "WAIT"
            qty = 0
            if d == 1 or cfg.allow_short_trades:
                qty = max(0, min(math.floor(cfg.capital * cfg.risk_per_trade_pct * size_mult / 100 / s["risk"]),
                                 math.floor(cfg.capital * cfg.max_alloc_pct / 100 / s["entry"])))
            if not ai_ok:
                s["passes_rules"] = False
                s["reject_reason"] = "; ".join(x for x in [s["reject_reason"], "AI ne is setup ko kamzor half mein rakha"] if x)
            s.update({
                "ai_ok": ai_ok,
                "p_ai": None if p_ai is None else round(p_ai, 3), "p_hist": None if p_hist is None else round(p_hist, 3),
                "n_hist": n_hist, "p_stock": None if p_stock is None else round(p_stock, 3), "n_stock": n_stock,
                "probability": None if p is None else round(p, 3),
                "expectancy_r": None if exp_r is None else round(exp_r, 2),
                "status": status, "qty": qty, "size_mult": size_mult, "capital_needed": round(qty * s["entry"]),
                "max_loss": round(qty * s["risk"]),
                "hold": _hold_estimate(trades, mkt.ticker, s["side"], s["entry_tf"], cfg.intraday),
            })
            plans.append(s)
    return plans


def _n(x):
    return 0 if x is None else x


def _good(p, cfg):
    return (p["passes_rules"] and p["probability"] is not None and p["probability"] >= cfg.min_probability
            and p["expectancy_r"] is not None and p["expectancy_r"] >= cfg.min_expectancy_r)


def decide(mkt: Market, plans: list, fund=None) -> dict:
    cfg = mkt.cfg
    rank = lambda p: (_good(p, cfg), {"IN ZONE": 2, "NEAR": 1, "WAIT": 0}[p["status"]], -9 if p["expectancy_r"] is None else p["expectancy_r"])
    longs = sorted([p for p in plans if p["direction"] == 1], key=rank, reverse=True)
    shorts = sorted([p for p in plans if p["direction"] == -1], key=rank, reverse=True)
    bl = longs[0] if longs else None
    bs = shorts[0] if shorts else None

    def conf(p):
        n = p["n_hist"]
        if p["probability"] >= 0.60 and n >= 30:
            return "HIGH"
        return "MEDIUM" if p["probability"] >= 0.50 and n >= 15 else "LOW"

    good_l = bl is not None and _good(bl, cfg)
    good_s = bs is not None and _good(bs, cfg)
    if cfg.allow_short_trades and good_s and (not good_l or _n(bs["expectancy_r"]) > _n(bl["expectancy_r"])):
        sig = {"IN ZONE": "SHORT NOW", "NEAR": "SHORT LIMIT", "WAIT": "WAIT FOR PRICE"}[bs["status"]]
        plan = bs
    elif good_l:
        sig = {"IN ZONE": "BUY NOW", "NEAR": "BUY LIMIT", "WAIT": "WAIT FOR PRICE"}[bl["status"]]
        plan = bl
    elif good_s and bs["status"] in ("IN ZONE", "NEAR"):
        sig, plan = "SELL / AVOID", bs
    else:
        sig, plan = "NO TRADE", None

    hold_word = "Aaj hi square-off karna hai (3:15 PM tak), overnight mat rakho." if cfg.intraday else \
        "Delivery buy kar sakte ho, SL zaroor lagao."
    explain = {
        "BUY NOW": f"Price abhi strong demand zone ke andar hai aur sab filters pass hain. {hold_word}",
        "BUY LIMIT": f"Price zone ke paas hai (≤{cfg.near_pct:g}%). Entry price par limit order laga ke rakho. {hold_word}",
        "SHORT NOW": f"Price strong supply zone mein hai, sab filters pass. Intraday short (sell pehle, buy baad mein). {hold_word}",
        "SHORT LIMIT": f"Price supply zone ke paas hai. Entry par sell limit order lagao (intraday short). {hold_word}",
        "WAIT FOR PRICE": "Setup achha hai par price abhi door hai. Alert lagao, jaldbaazi mein entry mat lo.",
        "SELL / AVOID": "Price strong supply zone par hai aur trend kamzor hai. Naya buy mat karo; holding hai to profit book/exit socho. "
                        "(Short selling delivery mein nahi hota.)",
        "NO TRADE": "Abhi koi high-probability setup nahi. Paise mat lagao — cash bhi ek position hai.",
    }[sig]
    confidence = conf(plan) if plan else None

    # ---------------- fundamentals layer: technicals say WHEN, fundamentals say WHETHER ----------------
    g = fund.grade if (fund is not None and cfg.use_fundamentals) else None
    fnote = ""
    if g and cfg.intraday:
        fnote = f" (Fundamentals: {g} — intraday mein ye decide nahi karta, sirf jaankari.)" if plan else ""
    elif g and sig in ("BUY NOW", "BUY LIMIT", "WAIT FOR PRICE"):
        if g == "WEAK" and cfg.fundamentals_gate:
            sig, confidence = "AVOID (WEAK FUNDAMENTALS)", None
            explain = ("Chart par setup hai, lekin company ke fundamentals kamzor hain"
                       + (f" ({'; '.join(fund.flags)})" if fund.flags else "") +
                       ". Delivery mein kamzor company hold karna risky hai — skip karo.")
        elif g == "UNKNOWN":
            confidence = {"HIGH": "MEDIUM", "MEDIUM": "LOW"}.get(confidence, confidence)
            fnote = " Fundamental data nahi mila — company khud check karo (Screener.in), confidence ek level kam."
        elif g == "STRONG":
            fnote = " Fundamentals bhi STRONG hain — achhi company, sahi price par."
        else:
            fnote = " Fundamentals theek-thaak (OK) hain."
    elif g and sig == "SELL / AVOID":
        fnote = (" Business achha hai (fundamentals STRONG) — bas price abhi mehenga zone mein hai; neeche demand zone ka wait karo."
                 if g == "STRONG" else " Fundamentals bhi kamzor — door raho." if g == "WEAK" else "")
    elif g and sig == "NO TRADE":
        fnote = (" Company fundamentally STRONG hai — watchlist mein rakho, achha demand zone banne/aane ka wait karo."
                 if g == "STRONG" else "")
    explain += fnote

    if not getattr(mkt, "data_ok", True) and sig in ("BUY NOW", "BUY LIMIT", "SHORT NOW", "SHORT LIMIT", "WAIT FOR PRICE"):
        sig, confidence = "DATA CHECK KARO", None
        explain = "Setup dikh raha hai, lekin data par shak hai: " + "; ".join(getattr(mkt, "data_notes", [])) + \
            ". Jab tak data sahi na ho, trade mat lo."

    return {"ticker": mkt.ticker, "signal": sig, "plan": plan, "confidence": confidence,
            "explain": explain, "fund": fund, "best_long": bl, "best_short": bs, "all_plans": plans,
            "trends": mkt.trends_at(mkt.next_day),
            "price": getattr(mkt, "live", None)["price"] if getattr(mkt, "live", None) else float(mkt.base["Close"].iloc[-1]),
            "market_trend": mkt.index.trend_at(mkt.mid, mkt.next_day) if mkt.index else None,
            "asof": mkt.base.index[-1], "data_notes": getattr(mkt, "data_notes", []),
            "live_price": live["price"] if (live := getattr(mkt, "live", None)) else None}
