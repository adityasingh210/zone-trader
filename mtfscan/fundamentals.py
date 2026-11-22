"""Fundamental health check: is this a business worth holding?

Data: Yahoo Finance company info + last ~4 years of annual statements (free).
Optional override: a fundamentals.csv you fill from Screener.in etc.

Each check returns PASS / FAIL / NA with a plain-language line. Score =
weighted % of the checks that could be evaluated. Grade:
  STRONG >= 70   OK 50-69   WEAK < 50   UNKNOWN (too little data)

NOTE: Yahoo only gives TODAY's numbers, not what was known 5 years ago, so
fundamentals are NOT part of the backtest / AI model. They act as a safety
gate on top: technicals decide WHEN, fundamentals decide WHETHER the company
is worth owning.
"""
import json
import math
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

FINANCIAL_SECTORS = {"Financial Services", "Financial"}
CR = 1e7  # 1 crore


@dataclass
class Check:
    group: str
    name: str
    status: str          # PASS / FAIL / NA
    value: str
    rule: str
    why: str
    weight: float = 1.0


@dataclass
class Fundamentals:
    ticker: str
    metrics: dict
    checks: list = field(default_factory=list)
    score: float = None
    grade: str = "UNKNOWN"
    flags: list = field(default_factory=list)   # big red flags in plain words
    source: str = "yahoo"

    def summary(self):
        if self.score is None:
            return "Fundamental data nahi mila"
        p = sum(c.status == "PASS" for c in self.checks)
        n = sum(c.status != "NA" for c in self.checks)
        return f"{self.grade} ({self.score:.0f}/100, {p}/{n} checks pass)"


# --------------------------------------------------------------------------- data
def _row(df, *names):
    if df is None or df.empty:
        return None
    for n in names:
        if n in df.index:
            s = pd.to_numeric(df.loc[n], errors="coerce")
            s = s[~s.index.duplicated()].sort_index(ascending=False).dropna()
            return s if len(s) else None
    return None


def _num(x):
    try:
        x = float(x)
        return None if math.isnan(x) or math.isinf(x) else x
    except (TypeError, ValueError):
        return None


def _cagr(series, years=3):
    """Growth per year between the latest value and `years` before (needs positive values)."""
    if series is None or len(series) < 2:
        return None
    k = min(years, len(series) - 1)
    new, old = series.iloc[0], series.iloc[k]
    if old is None or new is None or old <= 0 or new <= 0:
        return None
    return ((new / old) ** (1 / k) - 1) * 100


def metrics_from_yahoo(info: dict, inc: pd.DataFrame, bal: pd.DataFrame, cf: pd.DataFrame) -> dict:
    m = {
        "name": info.get("longName") or info.get("shortName"),
        "sector": info.get("sector"), "industry": info.get("industry"),
        "market_cap_cr": None if _num(info.get("marketCap")) is None else _num(info.get("marketCap")) / CR,
        "pe": _num(info.get("trailingPE")), "pb": _num(info.get("priceToBook")),
        "dividend_yield_pct": _num(info.get("dividendYield")),
        "roe_pct": None if _num(info.get("returnOnEquity")) is None else _num(info.get("returnOnEquity")) * 100,
        "net_margin_pct": None if _num(info.get("profitMargins")) is None else _num(info.get("profitMargins")) * 100,
        "debt_to_equity": None if _num(info.get("debtToEquity")) is None else _num(info.get("debtToEquity")) / 100,
        "current_ratio": _num(info.get("currentRatio")),
        "promoter_holding_pct": None if _num(info.get("heldPercentInsiders")) is None else _num(info.get("heldPercentInsiders")) * 100,
    }
    dy = m["dividend_yield_pct"]
    if dy is not None and dy < 0.2:          # some yfinance versions give 0.012 instead of 1.2
        m["dividend_yield_pct"] = dy * 100

    rev = _row(inc, "TotalRevenue", "OperatingRevenue")
    ni = _row(inc, "NetIncomeCommonStockholders", "NetIncome")
    ebit = _row(inc, "EBIT", "OperatingIncome")
    intr = _row(inc, "InterestExpense", "InterestExpenseNonOperating")
    assets = _row(bal, "TotalAssets")
    cl = _row(bal, "CurrentLiabilities")
    eq = _row(bal, "StockholdersEquity", "CommonStockEquity")
    debt = _row(bal, "TotalDebt")
    ocf = _row(cf, "OperatingCashFlow", "CashFlowFromContinuingOperatingActivities")
    fcf = _row(cf, "FreeCashFlow")

    m["sales_cagr_3y_pct"] = _cagr(rev)
    m["profit_cagr_3y_pct"] = _cagr(ni)
    if ni is not None and len(ni) >= 2:
        m["profit_years_positive"] = f"{int((ni > 0).sum())}/{len(ni)}"
        m["loss_making_now"] = bool(ni.iloc[0] <= 0)
    if ebit is not None and assets is not None and cl is not None:
        ce = assets.iloc[0] - cl.iloc[0]
        m["roce_pct"] = ebit.iloc[0] / ce * 100 if ce > 0 else None
    if ebit is not None and intr is not None and abs(intr.iloc[0]) > 0:
        m["interest_coverage"] = ebit.iloc[0] / abs(intr.iloc[0])
    if m["roe_pct"] is None and ni is not None and eq is not None and eq.iloc[0] > 0:
        m["roe_pct"] = ni.iloc[0] / eq.iloc[0] * 100
    if m["debt_to_equity"] is None and debt is not None and eq is not None and eq.iloc[0] > 0:
        m["debt_to_equity"] = debt.iloc[0] / eq.iloc[0]
    if ocf is not None and ni is not None:
        k = min(3, len(ocf), len(ni))
        tot_ni = ni.iloc[:k].sum()
        m["cash_conversion"] = ocf.iloc[:k].sum() / tot_ni if tot_ni > 0 else None
    if fcf is not None:
        m["fcf_positive_years"] = f"{int((fcf.iloc[:3] > 0).sum())}/{min(3, len(fcf))}"
    if m["pe"] is not None and m.get("profit_cagr_3y_pct") and m["profit_cagr_3y_pct"] > 0:
        m["peg"] = m["pe"] / m["profit_cagr_3y_pct"]
    return m


def fetch_fundamentals(ticker: str, cache_dir="data_cache", refresh=False) -> dict:
    """Metrics dict from Yahoo, cached for 7 days (fundamentals change quarterly)."""
    import datetime as dt

    p = Path(cache_dir) / f"{ticker}.fund.json"
    if p.exists() and not refresh and (dt.date.today() - dt.date.fromtimestamp(p.stat().st_mtime)).days < 7:
        return json.loads(p.read_text())
    import yfinance as yf

    t = yf.Ticker(ticker)
    info = t.info or {}
    get = lambda f: (lambda: f(pretty=False))
    frames = []
    for f in (t.get_income_stmt, t.get_balance_sheet, t.get_cashflow):
        try:
            frames.append(get(f)())
        except Exception:
            frames.append(None)
    m = metrics_from_yahoo(info, *frames)
    p.parent.mkdir(exist_ok=True)
    p.write_text(json.dumps(m, default=str, indent=1))
    return m


def load_override(path) -> dict:
    """fundamentals.csv: ticker,<metric>,... (same names as metrics). Blank = unknown."""
    if not path or not Path(path).exists():
        return {}
    df = pd.read_csv(path)
    out = {}
    for _, r in df.iterrows():
        t = str(r["ticker"]).strip().upper()
        out[t] = {k: (None if pd.isna(v) else v) for k, v in r.items() if k != "ticker"}
    return out


# --------------------------------------------------------------------------- checks
def _ck(group, name, val, ok, fmt, rule, why, weight=1.0):
    if val is None:
        return Check(group, name, "NA", "data nahi", rule, why, weight)
    return Check(group, name, "PASS" if ok(val) else "FAIL", fmt(val), rule, why, weight)


def evaluate(ticker: str, m: dict, source="yahoo") -> Fundamentals:
    fin = (m.get("sector") in FINANCIAL_SECTORS)
    pct = lambda v: f"{v:.1f}%"
    x = lambda v: f"{v:.2f}"
    C = []
    # ---- Quality: does the business earn well on its money?
    C.append(_ck("Quality", "ROE", m.get("roe_pct"), lambda v: v >= 15, pct, "≥ 15%",
                 "Shareholders ke har ₹100 par saal ka profit. 15%+ = achha business", 1.5))
    if not fin:
        C.append(_ck("Quality", "ROCE", m.get("roce_pct"), lambda v: v >= 15, pct, "≥ 15%",
                     "Poore lagaye paise (equity + karza) par return. 15%+ = efficient", 1.5))
    C.append(_ck("Quality", "Net profit margin", m.get("net_margin_pct"), lambda v: v >= (15 if fin else 8), pct,
                 "≥ 15%" if fin else "≥ 8%", "Har ₹100 ki sale mein kitna profit bachta hai"))
    # ---- Safety: can it survive bad times?
    if not fin:
        C.append(_ck("Safety", "Debt / Equity", m.get("debt_to_equity"), lambda v: v <= 1.0, x, "≤ 1",
                     "Karza apne paise se zyada na ho. Zyada karza = mandi mein khatra", 1.5))
        C.append(_ck("Safety", "Interest coverage", m.get("interest_coverage"), lambda v: v >= 3, x, "≥ 3x",
                     "Profit se byaaj kitni baar bhar sakte hain"))
        C.append(_ck("Safety", "Current ratio", m.get("current_ratio"), lambda v: v >= 1.0, x, "≥ 1",
                     "Agle 1 saal ke bills bharne layak cash/assets hain"))
    C.append(_ck("Safety", "Abhi profit mein", None if m.get("loss_making_now") is None else not m["loss_making_now"],
                 lambda v: v, lambda v: "haan" if v else "nahi (loss)", "profit > 0", "Loss wali company = zyada risk", 1.5))
    # ---- Growth
    C.append(_ck("Growth", "Sales growth (3 saal/yr)", m.get("sales_cagr_3y_pct"), lambda v: v >= 10, pct, "≥ 10%/yr",
                 "Business bada ho raha hai ya nahi", 1.5))
    C.append(_ck("Growth", "Profit growth (3 saal/yr)", m.get("profit_cagr_3y_pct"), lambda v: v >= 10, pct, "≥ 10%/yr",
                 "Kamai badh rahi hai ya nahi", 1.5))
    # ---- Cash: are profits real?
    if not fin:
        C.append(_ck("Cash", "Cash conversion", m.get("cash_conversion"), lambda v: v >= 0.8, x, "≥ 0.8",
                     "Kagaz wala profit asli cash mein aa raha hai ya nahi (kam = red flag)", 1.5))
        fy = m.get("fcf_positive_years")
        C.append(_ck("Cash", "Free cash flow positive", fy, lambda v: int(str(v).split("/")[0]) >= 2, str, "≥ 2 of 3 yrs",
                     "Kharche ke baad bhi cash bachta hai"))
    # ---- Valuation: am I overpaying?
    pe = m.get("pe")
    C.append(_ck("Valuation", "P/E", pe, lambda v: 0 < v <= 40, x, "0–40",
                 "Har ₹1 profit ke liye kitne ₹ de rahe ho. Bahut zyada = mehenga"))
    C.append(_ck("Valuation", "PEG", m.get("peg"), lambda v: v <= 2, x, "≤ 2",
                 "P/E ko growth se compare: growth ke hisaab se sasta/mehenga"))
    if fin:
        C.append(_ck("Valuation", "P/B", m.get("pb"), lambda v: v <= 4, x, "≤ 4", "Bank/NBFC ke liye book value se kitna mehenga"))
    # ---- Size
    C.append(_ck("Size", "Market cap", m.get("market_cap_cr"), lambda v: v >= 5000, lambda v: f"₹{v:,.0f} cr", "≥ ₹5,000 cr",
                 "Chhoti companies mein zyada utaar-chadhaav aur manipulation risk", 0.5))

    f = Fundamentals(ticker, m, C, source=source)
    done = [c for c in C if c.status != "NA"]
    if len(done) >= 5:
        f.score = round(100 * sum(c.weight for c in done if c.status == "PASS") / sum(c.weight for c in done), 1)
        f.grade = "STRONG" if f.score >= 70 else "OK" if f.score >= 50 else "WEAK"

    # big red flags override the score
    if m.get("loss_making_now"):
        f.flags.append("Company abhi loss mein hai")
    if not fin and (m.get("debt_to_equity") or 0) > 2:
        f.flags.append(f"Bahut zyada karza (D/E {m['debt_to_equity']:.1f})")
    if not fin and m.get("interest_coverage") is not None and m["interest_coverage"] < 1.5:
        f.flags.append("Profit se byaaj bhi mushkil se bhar pa rahi hai")
    if not fin and m.get("cash_conversion") is not None and m["cash_conversion"] < 0.5:
        f.flags.append("Profit cash mein convert nahi ho raha (accounting red flag)")
    if pe is not None and pe > 80:
        f.flags.append(f"Bahut mehenga (P/E {pe:.0f})")
    if f.flags and f.grade in ("STRONG", "OK"):
        f.grade = "WEAK" if len(f.flags) >= 2 else f.grade
    return f
