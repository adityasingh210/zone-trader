"""Aaj ka plan: how to split YOUR capital across today's best setups.

For 0..max_positions stocks it works out, for each candidate:
  shares  = min(risk rule: capital x risk% / (entry - SL),  equal split: capital / k / entry)
  expected ₹ = shares x (entry - SL) x (average R of similar past trades)  -  DP charge on sell
and keeps the split with the highest total expected ₹ where EVERY position is
expected to make money after charges. If nothing survives, the plan is "stay in cash".

Expected ₹ is a long-run average over many trades - any single trade can lose.
"""
import math

from .live import instructions

ACTIONABLE = ("BUY NOW", "BUY LIMIT", "SHORT NOW", "SHORT LIMIT")


def _size(p, capital, budget, risk_pct):
    by_risk = math.floor(capital * risk_pct * p.get("size_mult", 1.0) / 100 / p["risk"]) if p["risk"] > 0 else 0
    by_cash = math.floor(budget / p["entry"])
    return max(0, min(by_risk, by_cash))


def _position(d, capital, budget, cfg, risk_pct):
    p = d["plan"]
    q = _size(p, capital, budget, risk_pct)
    if q < 1 or p.get("expectancy_r") is None:
        return None
    dp = cfg.dp_charge * (2 if cfg.partial_r else 1)       # safe mode sells twice
    exp = q * p["risk"] * p["expectancy_r"] - dp
    amt = q * p["entry"]
    return {
        "ticker": d["ticker"], "signal": d["signal"], "side": p["side"], "shares": q, "amount": round(amt),
        "pct": round(amt / capital * 100, 1), "entry": p["entry"], "stop_loss": p["stop_loss"], "target": p["target"],
        # same management as the backtest: book part at partial_r, then stop on the rest -> entry
        "t1": (round(p["entry"] + (1 if p["side"] == "LONG" else -1) * cfg.partial_r * abs(p["entry"] - p["stop_loss"]), 2)
               if cfg.partial_r else None),
        "t1_qty": int(q * cfg.partial_frac) if cfg.partial_r else 0,
        "rr": p["rr"], "probability": p["probability"], "max_loss": round(q * p["risk"] + cfg.dp_charge),
        "max_loss_pct": round((q * p["risk"] + cfg.dp_charge) / capital * 100, 1),
        "max_profit": round(q * abs(p["target"] - p["entry"]) - cfg.dp_charge),
        "expected_rs": round(exp, 1), "hold": p.get("hold"), "reasons": p["reasons"], "explain": d["explain"],
        "dist_pct": p.get("dist_pct"), "size_mult": p.get("size_mult", 1.0), "sector": _sector(d), "fund": d.get("fund"), "confidence": d.get("confidence"), "live_price": d.get("live_price"),
    }


def _sector(d):
    f = d.get("fund")
    return ((f.metrics or {}).get("sector") if f is not None else None) or "Unknown"


def _sector_ok(pos, chosen, capital, cfg):
    cap = getattr(cfg, "max_sector_pct", 0.0)
    if not cap or pos["sector"] == "Unknown":
        return True
    used = sum(x["amount"] for x in chosen if x["sector"] == pos["sector"])
    return used + pos["amount"] <= cap * capital + 1e-9


def _best(cands, capital, cfg, risk_pct):
    best, best_total = [], 0.0
    for k in range(1, min(cfg.max_positions, len(cands)) + 1):
        chosen = []
        for d in cands:
            pos = _position(d, capital, capital / k, cfg, risk_pct)
            if pos and pos["expected_rs"] > 0 and _sector_ok(pos, chosen, capital, cfg):
                chosen.append(pos)
            if len(chosen) == k:
                break
        total = sum(x["expected_rs"] for x in chosen)
        if total > best_total + 1e-9:
            best, best_total = chosen, total
    return best


def _dist(d):
    """% from entry; unknown distance counts as far (999), never as near."""
    v = d["plan"].get("dist_pct")
    return 999.0 if v is None or v != v else float(v)


def plan(decisions, cfg, capital=None, skip=()):
    """skip: tickers already held (journal OPEN) - never recommended again while the trade is running."""
    capital = capital or cfg.capital
    held = {str(t).replace(".NS", "") for t in skip}
    cands = [d for d in decisions if d["signal"] in ACTIONABLE and d["plan"] is not None
             and (d["plan"].get("expectancy_r") or 0) > 0 and str(d["ticker"]).replace(".NS", "") not in held]
    score = (lambda d: d["plan"].get("p_ai") or 0) if cfg.use_ai_gate else (lambda d: d["plan"]["expectancy_r"])
    near = getattr(cfg, "near_entry_pct", 0.0)
    # setups close to entry first (a limit order far away rarely fills; backtest: no edge difference
    # between zones touched soon or late), then by AI score / expectancy
    cands.sort(key=lambda d: (0 if near and _dist(d) <= near else 1, -score(d)))
    positions = _best(cands, capital, cfg, cfg.risk_per_trade_pct)
    notes = []
    alt = None
    if not cands:
        notes.append("Aaj koi high-probability setup nahi mila. Poora paisa cash mein rakho — ye bhi ek decision hai.")
    elif not positions:
        notes.append(f"Setups hain, lekin ₹{capital:,.0f} par {cfg.risk_per_trade_pct:g}% risk ke saath position itni chhoti "
                     f"banti hai ki ₹{cfg.dp_charge:g} ka DP charge saara expected profit kha jata hai.")
        for alt_risk in (2.0, 3.0, 5.0):              # smallest extra risk that makes charges worth paying
            if alt_risk <= cfg.risk_per_trade_pct:
                continue
            alt = _best(cands, capital, cfg, alt_risk)
            if alt:
                notes.append(f"Agar aap ek trade mein capital ka {alt_risk:g}% tak risk lene ko taiyaar ho "
                             f"(risk setting {alt_risk:g}), to neeche wala plan banta hai. Ye zyada risky hai.")
                break
    for x in positions + (alt or []):
        x["steps"] = instructions(x, cfg, live_price=x.get("live_price"))
    invested = sum(p["amount"] for p in positions)
    if positions and capital < 10_000:
        notes.append("Chhote capital par charges ka asar bada hai (asli data test: ₹2,000 ko 2–3 stocks mein baantne par "
                     "average loss, 1 stock mein lagbhag break-even). ₹10,000+ par edge saaf dikhta hai.")
    return {"capital": capital, "positions": positions, "cash": round(capital - invested),
            "cash_pct": round((capital - invested) / capital * 100, 1), "notes": notes, "alternative": alt,
            "expected_total": round(sum(p["expected_rs"] for p in positions), 1)}
