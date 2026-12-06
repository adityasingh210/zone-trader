"""Investment mode: a 5-ETF portfolio, no stop-loss, rules for when to buy, rebalance and exit.

Tested on real NSE ETF prices (2012-2026, costs + ₹14.75 DP per sell included):
  * Equal 20% each in NIFTYBEES, JUNIORBEES, BANKBEES, GOLDBEES, MON100
      lump sum : ~16%/yr (2012-26), ~21%/yr (2023-26), worst fall about -19%
      SIP ₹10k : ~16.3%/yr vs ~11.9%/yr for a Nifty-only SIP
  * Rebalance only when an ETF drifts more than 25% away from its 20% share (i.e. below 15% or above 25%):
      same return as monthly rebalancing, ~10x lower charges.
  * Timing (leaving when below the 200-day average) LOWERED returns by 3.5-5.5%/yr -> not used.
  * Doubling the SIP when Nifty is 10%+ below its high added only ~0.1%/yr.
Past results are not a guarantee; this is not financial advice.
"""
import json
import math
from pathlib import Path

import pandas as pd

ETFS = {
    "NIFTYBEES": "Nifty 50 (India ke 50 sabse bade)",
    "JUNIORBEES": "Nifty Next 50 (agle 50 bade)",
    "BANKBEES": "Bank Nifty (bade banks)",
    "GOLDBEES": "Gold",
    "MON100": "Nasdaq 100 (US tech: Apple, Microsoft, Nvidia...)",
}
TARGET = 1 / len(ETFS)      # 20% each
BAND = 0.25                 # rebalance when weight < 15% or > 25%
HOLDINGS_FILE = Path("holdings.json")


def load_holdings():
    try:
        return {k: float(v) for k, v in json.loads(HOLDINGS_FILE.read_text()).items() if k in ETFS}
    except Exception:
        return {k: 0.0 for k in ETFS}


def save_holdings(units: dict):
    from .data import atomic_write

    txt = json.dumps({k: float(units.get(k, 0)) for k in ETFS}, indent=1)
    atomic_write(HOLDINGS_FILE, lambda tmp: Path(tmp).write_text(txt))


def etf_prices(cfg, csv_dir=None, source="auto"):
    """Latest close (or live price) for each ETF, plus Nifty's distance from its 1-year high."""
    from .data import load_with_checks

    out, notes, nifty_df = {}, [], None
    for t in ETFS:
        try:
            tfs, ok, n, live = load_with_checks(t + ".NS", cfg, source, csv_dir)
            d = tfs["D"]
            out[t] = live["price"] if live else float(d["Close"].iloc[-1])
            if t == "NIFTYBEES":
                nifty_df = d
            if not ok:
                notes.append(f"{t}: {'; '.join(n)}")
        except Exception as e:
            notes.append(f"{t}: price nahi mila ({e})")
    dip = None
    if nifty_df is not None and len(nifty_df) > 250:
        hi = nifty_df["Close"].iloc[-252:].max()
        dip = round((1 - nifty_df["Close"].iloc[-1] / hi) * 100, 1)
    return out, dip, notes


def plan_new_money(amount: float, prices: dict, units: dict):
    """Spend new money (buy only) so the portfolio moves toward 20% each.
    Whole units only: one unit at a time goes to the ETF that is furthest below its target and still
    affordable, until the money left cannot buy any unit. With small amounts the 5 ETFs won't all be
    20% at once - they even out over the next months as more money comes in."""
    vals = {k: units.get(k, 0) * prices[k] for k in prices}
    buy = {k: 0 for k in prices}
    left = amount
    total_after = sum(vals.values()) + amount
    while True:
        afford = [k for k in prices if 0 < prices[k] <= left]       # a 0/negative price would loop forever
        if not afford:
            break
        k = max(afford, key=lambda x: (total_after * TARGET - vals[x]) / total_after)
        buy[k] += 1
        vals[k] += prices[k]
        left -= prices[k]
    rows = [{"ETF": k, "Kya hai": ETFS[k], "Price": round(prices[k], 2), "Kharido (units)": buy[k],
             "₹": round(buy[k] * prices[k])} for k in prices]
    df = pd.DataFrame(rows)
    df.attrs["left"] = round(left)
    return df


def rebalance_check(prices: dict, units: dict):
    vals = {k: units.get(k, 0) * prices[k] for k in prices}
    total = sum(vals.values())
    if total <= 0:
        return None, pd.DataFrame()
    rows, need = [], False
    for k in prices:
        w = vals[k] / total
        off = abs(w - TARGET) > BAND * TARGET
        need |= off
        delta = total * TARGET - vals[k]
        q = int(delta / prices[k])
        rows.append({"ETF": k, "Abhi ₹": round(vals[k]), "Abhi %": round(w * 100, 1), "Target %": 20,
                     "Action": ("BECHO " + str(-q) + " units" if q < 0 else "KHARIDO " + str(q) + " units") if off and q else "—"})
    return need, pd.DataFrame(rows)
