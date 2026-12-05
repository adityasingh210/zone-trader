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
import threading
import time
import urllib.parse
from pathlib import Path

import pandas as pd

from .data import clean

NSE_GITHUB = "https://raw.githubusercontent.com/BennyThadikaran/eod2_data/main/daily/{}.csv"


_local = threading.local()


def _http():
    """One HTTP session PER THREAD (requests.Session isn't guaranteed thread-safe), retrying 429 / 5xx with backoff."""
    s = getattr(_local, "session", None)
    if s is None:
        import requests
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry

        s = requests.Session()
        retry = Retry(total=3, backoff_factor=1.0, status_forcelist=(429, 500, 502, 503, 504),
                      allowed_methods=frozenset({"GET", "POST"}))
        s.mount("https://", HTTPAdapter(max_retries=retry))
        _local.session = s
    return s


def _get(url, **kw):
    r = _http().get(url, timeout=30, **kw)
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
_master_lock = threading.Lock()


def dhan_enabled():
    return bool(os.environ.get("DHAN_CLIENT_ID") and os.environ.get("DHAN_ACCESS_TOKEN"))


def _dhan_security_id(symbol):
    global _master_cache
    with _master_lock:                    # 6 download threads may ask at once: load the master only once
        if _master_cache is None:
            _master_cache = _load_master()
    sid = _master_cache.get(symbol.upper())
    if not sid:
        raise ValueError(f"Dhan security id not found for {symbol}")
    return sid


def _load_master(cache_dir="data_cache"):
    """Dhan's instrument list (~30 MB) - kept on disk for a day instead of downloading on every start."""
    p = Path(cache_dir) / "dhan_scrip_master.csv"
    if p.exists() and time.time() - p.stat().st_mtime < 24 * 3600:
        text = p.read_text(encoding="utf-8")
    else:
        text = _get(_MASTER).text
        p.parent.mkdir(exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, p)                 # atomic: other threads/processes never see half a file
    m = pd.read_csv(io.StringIO(text), low_memory=False)
    m = m[(m["SEM_EXM_EXCH_ID"] == "NSE") & (m["SEM_SEGMENT"] == "E")]
    if "SEM_SERIES" in m:
        m = m[m["SEM_SERIES"].isin(["EQ", "BE"])]
    return dict(zip(m["SEM_TRADING_SYMBOL"].str.upper(), m["SEM_SMST_SECURITY_ID"].astype(str)))


def _dhan_post(path, body):
    r = _http().post("https://api.dhan.co/v2" + path, json=body, timeout=30, headers={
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
    from .data import apply_splits, yahoo_splits

    sp = yahoo_splits(ticker if ticker.endswith(".NS") else ticker + ".NS")
    if len(sp):                              # real corporate actions known -> use them, no guessing
        return apply_splits(clean(df, fix_splits=False), sp)
    return clean(df)                         # fallback: ratio-gap check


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
