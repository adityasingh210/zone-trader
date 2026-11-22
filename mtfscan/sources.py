"""Extra data sources + cross-checking, so one bad source can't trigger a trade.

  nse_github : NSE's own daily reports, collected in the public repo BennyThadikaran/eod2_data
               (split/bonus adjusted, updated weekly). Free, official origin, but up to ~1 week behind.
  dhan       : Dhan Data API (paid, ₹499/month). Only used if DHAN_CLIENT_ID and DHAN_ACCESS_TOKEN are set.
               NOTE: written from Dhan's docs, not tested with a live account.

cross_check(): compares closing prices of two sources on their common recent days.
If they disagree by more than 1% (median), the stock is flagged and no trade is suggested.
"""
import io
import os
import time
import urllib.parse
from pathlib import Path

import pandas as pd

from .data import clean

NSE_GITHUB = "https://raw.githubusercontent.com/BennyThadikaran/eod2_data/main/daily/{}.csv"


def _get(url, **kw):
    import requests

    r = requests.get(url, timeout=30, **kw)
    r.raise_for_status()
    return r


def fetch_nse_github(ticker: str, cache_dir="data_cache", max_age_s=12 * 3600) -> pd.DataFrame:
    sym = ticker.replace(".NS", "").replace(".BO", "").lower()
    p = Path(cache_dir) / f"{ticker}.nse.csv"
    if p.exists() and time.time() - p.stat().st_mtime < max_age_s:
        df = pd.read_csv(p, parse_dates=["Date"]).set_index("Date")
    else:
        txt = _get(NSE_GITHUB.format(urllib.parse.quote(sym))).text
        df = pd.read_csv(io.StringIO(txt), parse_dates=["Date"]).set_index("Date")
        p.parent.mkdir(exist_ok=True)
        df.to_csv(p)
    return clean(df)


def cross_check(a: pd.DataFrame, b: pd.DataFrame, days=20, tol_pct=1.0):
    """Return (ok, message). Compares Close on the last `days` dates both sources have."""
    common = a.index.intersection(b.index)[-days:]
    if len(common) < 5:
        return True, "cross-check skipped (overlap kam)"
    diff = ((a.loc[common, "Close"] - b.loc[common, "Close"]).abs() / b.loc[common, "Close"] * 100)
    med, mx = float(diff.median()), float(diff.max())
    if med > tol_pct:
        return False, f"Yahoo aur NSE data match nahi kar rahe (median {med:.1f}% fark) — data check karo"
    if mx > 5 * tol_pct:
        return False, f"Kisi din {mx:.1f}% ka fark — split/bonus ya galat candle ho sakti hai"
    return True, f"Yahoo vs NSE match (median fark {med:.2f}%)"


# ----------------------------------------------------------------------------- Dhan (optional, paid)
_MASTER = "https://images.dhan.co/api-data/api-scrip-master.csv"
_master_cache = None


def dhan_enabled():
    return bool(os.environ.get("DHAN_CLIENT_ID") and os.environ.get("DHAN_ACCESS_TOKEN"))


def _dhan_security_id(symbol):
    global _master_cache
    if _master_cache is None:
        m = pd.read_csv(io.StringIO(_get(_MASTER).text), low_memory=False)
        m = m[(m["SEM_EXM_EXCH_ID"] == "NSE") & (m["SEM_SEGMENT"] == "E")]
        if "SEM_SERIES" in m:
            m = m[m["SEM_SERIES"].isin(["EQ", "BE"])]
        _master_cache = dict(zip(m["SEM_TRADING_SYMBOL"].str.upper(), m["SEM_SMST_SECURITY_ID"].astype(str)))
    sid = _master_cache.get(symbol.upper())
    if not sid:
        raise ValueError(f"Dhan security id not found for {symbol}")
    return sid


def _dhan_post(path, body):
    import requests

    r = requests.post("https://api.dhan.co/v2" + path, json=body, timeout=30, headers={
        "access-token": os.environ["DHAN_ACCESS_TOKEN"], "client-id": os.environ["DHAN_CLIENT_ID"],
        "Content-Type": "application/json", "Accept": "application/json"})
    r.raise_for_status()
    d = r.json()
    df = pd.DataFrame({"Open": d["open"], "High": d["high"], "Low": d["low"], "Close": d["close"],
                       "Volume": d["volume"]},
                      index=pd.to_datetime(d["timestamp"], unit="s", utc=True).tz_convert("Asia/Kolkata"))
    return df


def fetch_dhan_daily(ticker, years=10):
    sym = ticker.replace(".NS", "")
    end = pd.Timestamp.today()
    body = {"securityId": _dhan_security_id(sym), "exchangeSegment": "NSE_EQ", "instrument": "EQUITY",
            "expiryCode": 0, "oi": False, "fromDate": (end - pd.DateOffset(years=years)).strftime("%Y-%m-%d"),
            "toDate": end.strftime("%Y-%m-%d")}
    df = _dhan_post("/charts/historical", body)
    df.index = df.index.tz_localize(None).normalize()
    return clean(df)


def fetch_dhan_intraday(ticker, interval=15, days=85):
    sym = ticker.replace(".NS", "")
    end = pd.Timestamp.now()
    body = {"securityId": _dhan_security_id(sym), "exchangeSegment": "NSE_EQ", "instrument": "EQUITY",
            "interval": str(interval), "oi": False,
            "fromDate": (end - pd.Timedelta(days=days)).strftime("%Y-%m-%d 09:15:00"),
            "toDate": end.strftime("%Y-%m-%d %H:%M:%S")}
    df = _dhan_post("/charts/intraday", body)
    df.index = df.index.tz_localize(None)
    return clean(df)
