"""Price data: Yahoo Finance (free) or your CSVs, turned into the 3 timeframes a profile needs.

Timestamp convention (important for "no peeking into the future"):
  swing    : Daily bars labelled by date, Weekly by Friday, Monthly by month-end.
             Decisions are made for the NEXT day, so a bar is usable once its label < decision time.
  intraday : every bar is labelled by its END time (a 10:15-10:30 candle is stamped 10:30),
             so "bar label < decision time" means the candle had fully closed.
"""
import datetime as dt
import os
import time
from pathlib import Path

import pandas as pd

COLS = ["Open", "High", "Low", "Close", "Volume"]
AGG = {"Open": "first", "High": "max", "Low": "min", "Close": "last", "Volume": "sum"}
SESSION_OPEN, SESSION_CLOSE = dt.time(9, 15), dt.time(15, 30)


def normalize_ticker(t: str) -> str:
    t = t.strip().upper()
    if not t or t.startswith("^") or "." in t or "=" in t or t.endswith(("-USD", "-INR", "-EUR")):
        return t                                   # index, already suffixed, crypto/FX
    return t + ".NS"                               # NSE by default; use .BO for BSE


def atomic_write(path, write_fn, suffix=".tmp"):
    """Write via a UNIQUE temp file in the same folder, then os.replace -> readers never see half a file,
    and two threads writing at once can't clash on the same temp name."""
    import tempfile

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=suffix)
    os.close(fd)
    try:
        write_fn(tmp)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise


_SPLIT_RATIOS = (1.5, 2, 3, 4, 5, 10, 20)   # 1:2 bonus, 1:1 bonus or 1:2 split, 1:5 split, 1:10 ...


def fix_unadjusted_splits(df: pd.DataFrame, min_drop=0.30, tol=0.03) -> pd.DataFrame:
    """Some sources leave a bonus/split unadjusted: a fake 50-90% overnight 'crash' that creates false
    zones and fake stop-loss hits. If the overnight gap (prev close -> open) matches a common
    split/bonus ratio (2 = 1:1 bonus or 1:2 split, 5, 10 ...) within 3%, scale all earlier prices down
    (and volumes up) by that ratio. Real crashes rarely land exactly on such a ratio."""
    if len(df) < 2:
        return df
    o, c = df["Open"].to_numpy(float), df["Close"].to_numpy(float)
    events = []
    for i in range(1, len(df)):
        if o[i] <= 0 or c[i - 1] <= 0 or o[i] > c[i - 1] * (1 - min_drop):
            continue
        ratio = c[i - 1] / o[i]
        best = min(_SPLIT_RATIOS, key=lambda r: abs(ratio / r - 1))
        if abs(ratio / best - 1) <= tol:
            events.append((i, best))
    if not events:
        return df
    df = df.astype({k: float for k in df.columns if k in ("Open", "High", "Low", "Close", "Volume", "Delivery")})
    px = [k for k in ("Open", "High", "Low", "Close") if k in df]
    vol = [k for k in ("Volume", "Delivery") if k in df]
    for i, r in events:
        df.iloc[:i, [df.columns.get_loc(k) for k in px]] /= r
        for k in vol:
            df.iloc[:i, df.columns.get_loc(k)] = df[k].iloc[:i] * r
    df.attrs["split_fixes"] = [(str(df.index[i].date()), r) for i, r in events]
    return df


def apply_splits(df: pd.DataFrame, splits: pd.Series) -> pd.DataFrame:
    """Adjust with REAL corporate actions (e.g. Yahoo's split list: date -> ratio, 2.0 = 1:1 bonus / 1:2 split).
    Prices before the ex-date are divided by the ratio, share volumes multiplied."""
    if splits is None or len(splits) == 0:
        return df
    df = df.astype({k: float for k in df.columns if k in ("Open", "High", "Low", "Close", "Volume", "Delivery")})
    for d, r in splits.items():
        r = float(r)
        if r <= 0 or r == 1:
            continue
        d = pd.Timestamp(d)
        d = d.tz_convert("Asia/Kolkata").tz_localize(None) if d.tz is not None else d
        idx = df.index.tz_convert("Asia/Kolkata").tz_localize(None) if df.index.tz is not None else df.index
        before = idx < d.normalize()
        for k in ("Open", "High", "Low", "Close"):
            df.loc[before, k] /= r
        for k in ("Volume", "Delivery"):          # Delivery here = delivered QUANTITY (NSE DLV_QTY), not a %
            if k in df:
                df.loc[before, k] *= r
    return df


def clean(df: pd.DataFrame, fix_splits: bool = True) -> pd.DataFrame:
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    if "DLV_QTY" in df.columns:
        df = df.rename(columns={"DLV_QTY": "Delivery"})
    df = df.rename(columns=str.title)
    if "Volume" not in df:
        df["Volume"] = 0
    df = df[COLS + (["Delivery"] if "Delivery" in df.columns else [])].copy()
    df.index = pd.to_datetime(df.index)
    if df.index.tz is not None:
        ist = df.index.tz_convert("Asia/Kolkata").tz_localize(None)
        if str(df.index.tz) == "UTC" and (df.index.hour == 0).all() and (df.index.minute == 0).all():
            ist = ist.normalize()                    # daily bars stamped at UTC midnight: keep the same date
        df.index = ist
    df = df.sort_index()
    df = df[~df.index.duplicated(keep="last")]
    df = df.dropna(subset=["Open", "High", "Low", "Close"])
    df = df[(df["High"] >= df["Low"]) & (df["Close"] > 0)]
    if fix_splits and len(df) > 1 and (df.index == df.index.normalize()).all():      # daily bars only
        df = fix_unadjusted_splits(df)
    return df


def resample(df: pd.DataFrame, rule: str, **kw) -> pd.DataFrame:
    agg = dict(AGG, **({"Delivery": "sum"} if "Delivery" in df.columns else {}))
    return df.resample(rule, **kw).agg(agg).dropna(subset=["Open", "Close"])


# --------------------------------------------------------------------------- swing
def build_timeframes(daily: pd.DataFrame) -> dict:
    """D = daily, W = weekly (Mon-Fri), M = monthly."""
    return {"D": daily, "W": resample(daily, "W-FRI"), "M": resample(daily, "ME")}


# --------------------------------------------------------------------------- intraday
def _session(df):
    t = df.index.time
    return df[(t >= SESSION_OPEN) & (t < SESSION_CLOSE)]


def _end_labels(df, minutes):
    """start-labelled bars -> end-labelled, never past the 15:30 close."""
    end = df.index + pd.Timedelta(minutes=minutes)
    close = df.index.normalize() + pd.Timedelta(hours=15, minutes=30)
    out = df.copy()
    out.index = end.where(end <= close, close)
    return out


def _daily_end(df):
    out = df.copy()
    out.index = df.index.normalize() + pd.Timedelta(hours=15, minutes=30)
    return out


def intraday_from_15m(df15: pd.DataFrame) -> dict:
    """Build 15m / 1h / 1d (all end-labelled) from start-labelled 15-minute bars."""
    df15 = _session(df15)
    h1 = resample(df15, "60min", offset="15min", label="left", closed="left")
    h1 = h1[(h1.index.time >= SESSION_OPEN) & (h1.index.time < SESSION_CLOSE)]
    d1 = resample(df15, "1D")
    return {"15m": _end_labels(df15, 15), "1h": _end_labels(h1, 60), "1d": _daily_end(d1)}


# --------------------------------------------------------------------------- download / cache
def _yahoo(ticker, period, interval):
    import yfinance as yf

    # auto_adjust=False: prices stay as traded (split-adjusted only). Dividend-adjusted prices would put
    # entry/SL levels a little away from the real price you'd place an order at.
    df = yf.Ticker(ticker).history(period=period, interval=interval, auto_adjust=False, actions=True)
    if df is None or df.empty:
        raise ValueError(f"No {interval} data for {ticker}")
    # Yahoo already adjusts prices for splits/bonuses using its corporate-action list -> no guessing needed
    return clean(df, fix_splits=False)


def yahoo_splits(ticker) -> pd.Series:
    """Real split/bonus list from Yahoo (date -> ratio). Empty on any error."""
    try:
        import yfinance as yf

        s = yf.Ticker(ticker).splits
        if s is not None and len(s):
            s.index = pd.to_datetime(s.index).tz_localize(None) if s.index.tz is not None else pd.to_datetime(s.index)
            return s[s > 0]
    except Exception:
        pass
    return pd.Series(dtype=float)


def _cached(ticker, tag, max_age_s, loader, cache_dir="data_cache", refresh=False):
    d = Path(cache_dir)
    d.mkdir(exist_ok=True)
    p = d / f"{ticker}.{tag}.csv"
    if p.exists() and not refresh and time.time() - p.stat().st_mtime < max_age_s:
        return load_csv(p, fix_splits=False)          # saved already adjusted
    df = loader()
    atomic_write(p, lambda tmp: df.rename_axis("Date").to_csv(tmp))
    return df


def fetch_daily(ticker: str, years: int = 10) -> pd.DataFrame:
    return _yahoo(ticker, f"{years}y", "1d")


def fetch_daily_cached(ticker, years=10, refresh=False):
    from .live import market_state

    # cache is valid only if written after the last time new daily data could appear (IST):
    # today 15:35 once the market has closed, else midnight. During market hours: 3 minutes.
    now = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None)
    fresh_from = now.normalize()
    if now >= fresh_from + pd.Timedelta(hours=15, minutes=35):
        fresh_from += pd.Timedelta(hours=15, minutes=35)
    max_age = max(60.0, (now - fresh_from).total_seconds())
    if market_state() == "OPEN":
        max_age = 180
    return _cached(ticker, "1d", max_age, lambda: fetch_daily(ticker, years), refresh=refresh)


def fetch_intraday(ticker, refresh=False) -> dict:
    """Yahoo limits: 15m = last 60 days, 1h = last 730 days. Cached for 5 minutes."""
    m15 = _session(_cached(ticker, "15m", 300, lambda: _yahoo(ticker, "60d", "15m"), refresh=refresh))
    h1 = _session(_cached(ticker, "60m", 300, lambda: _yahoo(ticker, "730d", "60m"), refresh=refresh))
    d1 = _cached(ticker, "1d_5y", 300, lambda: _yahoo(ticker, "5y", "1d"), refresh=refresh)
    now = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None)
    out = {"15m": _end_labels(m15, 15), "1h": _end_labels(h1, 60), "1d": _daily_end(d1)}
    return {k: v[v.index <= now] for k, v in out.items()}      # drop the candle still forming


def load_csv(path, fix_splits=True) -> pd.DataFrame:
    """Your own CSVs / research data: unknown source, so the split-gap check runs (fix_splits=True)."""
    df = pd.read_csv(path)
    date_col = next(c for c in df.columns if c.lower() in ("date", "datetime", "timestamp"))
    return clean(df.set_index(date_col), fix_splits=fix_splits)


def find_csv(csv_dir, ticker: str):
    d = Path(csv_dir)
    for name in (ticker, ticker.replace(".NS", "").replace(".BO", "")):
        p = d / f"{name}.csv"
        if p.exists():
            return p
    return None


def load_profile_data(ticker: str, cfg, csv_dir=None, refresh=False) -> dict:
    """Return {tf: DataFrame} for the profile's 3 timeframes."""
    if csv_dir:
        p = find_csv(csv_dir, ticker)
        if not p:
            raise FileNotFoundError(f"no CSV in {csv_dir}")
        df = load_csv(p)
        return intraday_from_15m(df) if cfg.intraday else build_timeframes(df)
    if cfg.intraday:
        return fetch_intraday(ticker, refresh)
    return build_timeframes(fetch_daily_cached(ticker, cfg.years_of_data, refresh))


def load_with_checks(ticker, cfg, source="auto", csv_dir=None, refresh=False):
    """Load the profile's timeframes from the chosen source and cross-check daily closes
    against NSE's own data. Returns (tfs, ok, notes, live). ok=False -> don't trade this stock today.
    live = today's unfinished candle during market hours (swing), else None."""
    from . import sources as S
    from .live import split_live

    notes, ok, live = [], True, None
    if csv_dir:
        return load_profile_data(ticker, cfg, csv_dir, refresh), True, ["offline CSV"], None
    daily = None
    if cfg.intraday:
        if source == "dhan" and S.dhan_enabled():
            m15, h1 = S.fetch_dhan_intraday(ticker, 15), S.fetch_dhan_intraday(ticker, 60)
            daily = S.fetch_dhan_daily(ticker, 5)
            tfs = {"15m": _end_labels(_session(m15), 15), "1h": _end_labels(_session(h1), 60), "1d": _daily_end(daily)}
            now = pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None)
            tfs = {k: v[v.index <= now] for k, v in tfs.items()}
            notes.append("data: Dhan")
        else:
            tfs = fetch_intraday(ticker, refresh)
            notes.append("data: Yahoo")
        daily_for_check = tfs["1d"].copy()
        daily_for_check.index = daily_for_check.index.normalize()
    else:
        try:
            if source == "dhan" and S.dhan_enabled():
                daily, src = S.fetch_dhan_daily(ticker, cfg.years_of_data), "Dhan"
            elif source == "nse":
                daily, src = S.fetch_nse_github(ticker), "NSE (GitHub)"
            else:
                daily, src = fetch_daily_cached(ticker, cfg.years_of_data, refresh), "Yahoo"
        except Exception as e:
            if source == "nse":
                raise
            notes.append(f"{source} fail ({e}) -> NSE (GitHub) data use kiya")
            daily, src = S.fetch_nse_github(ticker), "NSE (GitHub)"
        notes.append(f"data: {src}")
        daily, live = split_live(daily)
        if live:
            notes.append(f"live price ₹{live['price']:,.2f} ({live['time']:%H:%M})")
        tfs = build_timeframes(daily)
        daily_for_check = daily

    if not ticker.startswith("^") and "NSE" not in notes[-1]:
        try:
            ok_x, msg = S.cross_check(daily_for_check, S.fetch_nse_github(ticker))
            ok &= ok_x
            notes.append(msg)
        except Exception as e:
            notes.append(f"NSE cross-check nahi ho paya ({type(e).__name__})")

    last = tfs[cfg.tfs[0]].index[-1]
    age = (pd.Timestamp.now().normalize() - last.normalize()).days
    if age > (5 if not cfg.intraday else 3):
        ok = False
        notes.append(f"data {age} din purana hai (last {last.date()}) — fresh data ke bina trade nahi")
    return tfs, ok, notes, live
