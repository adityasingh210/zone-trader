"""Market clock + live price + exact order instructions (what to click in your broker app)."""
import math

import pandas as pd

OPEN_T, CLOSE_T = pd.Timestamp("09:15").time(), pd.Timestamp("15:30").time()


def now_ist():
    return pd.Timestamp.now(tz="Asia/Kolkata").tz_localize(None)


def market_state(now=None):
    """OPEN / PRE (before 9:15 on a weekday) / CLOSED. NSE holidays are not known -> treated as weekdays."""
    now = now or now_ist()
    if now.weekday() >= 5:
        return "CLOSED"
    if now.time() < OPEN_T:
        return "PRE"
    return "OPEN" if now.time() < CLOSE_T else "CLOSED"


def next_session(now=None):
    now = now or now_ist()
    d = now.normalize()
    if market_state(now) in ("OPEN", "PRE"):
        return d
    d += pd.offsets.BDay(1)
    return d


def split_live(daily: pd.DataFrame, now=None):
    """During market hours Yahoo's last daily candle is today's UNFINISHED candle.
    Analysis must use finished candles only (like the backtest); today's candle becomes the live quote."""
    now = now or now_ist()
    if len(daily) and daily.index[-1].normalize() == now.normalize() and market_state(now) == "OPEN":
        last = daily.iloc[-1]
        live = {"price": float(last["Close"]), "high": float(last["High"]), "low": float(last["Low"]),
                "open": float(last["Open"]), "time": now}
        return daily.iloc[:-1], live
    return daily, None


def tick(x, up=False):
    """Round to NSE tick (0.05)."""
    f = math.ceil if up else math.floor
    return round(f(round(x / 0.05, 6)) * 0.05, 2)


def instructions(x, cfg, state=None, now=None, live_price=None):
    """Step-by-step orders for one planned position."""
    now = now or now_ist()
    state = state or market_state(now)
    sess = next_session(now)
    day_txt = "aaj" if sess.normalize() == now.normalize() else f"{sess:%d %b (%a)}"
    long_ = x["side"] == "LONG"
    buy, sell = ("BUY", "SELL") if long_ else ("SELL (short)", "BUY back")
    entry = x["entry"]
    price = entry
    if x["signal"] in ("BUY NOW", "SHORT NOW") and live_price:
        price = tick(min(entry, live_price) if long_ else max(entry, live_price), up=not long_)
    valid_until = (sess + pd.offsets.BDay(10)).date()
    exit_by = (sess + pd.offsets.BDay(cfg.max_hold_bars)).date()
    prod = "Intraday (MIS)" if cfg.intraday else "Delivery (CNC)"
    steps = []
    if cfg.intraday:
        steps.append(f"{day_txt} 2:45 PM se pehle: LIMIT {buy} {x['shares']} shares @ ₹{price:,.2f} · Product {prod}.")
        steps.append(f"Fill hote hi STOP-LOSS order: {sell} @ trigger ₹{x['stop_loss']:,.2f}, aur target ₹{x['target']:,.2f} par LIMIT {sell} (ya bracket/cover order).")
        steps.append("3:15 PM tak SL/target na lage to khud band karo (broker 3:20 ke aas-paas auto square-off karta hai, extra charge lagta hai).")
        return steps
    if x["signal"] in ("BUY NOW",):
        when = f"{day_txt} 3:20 PM se pehle" if state == "OPEN" else f"{day_txt} 9:15 ke baad (ya abhi AMO order)"
        steps.append(f"{when}: LIMIT BUY {x['shares']} shares @ ₹{price:,.2f} · Product {prod}. "
                     f"Price ₹{entry:,.2f} se upar chala jaye to peechhe mat bhaago — tab GTT @ ₹{entry:,.2f} lagao.")
    else:
        steps.append(f"GTT / Forever order lagao: BUY {x['shares']} shares @ ₹{entry:,.2f} (trigger + limit dono ₹{entry:,.2f}) · "
                     f"Product {prod}. {valid_until:%d %b} tak fill na ho to cancel kar dena.")
    steps.append(f"Buy fill hote hi OCO GTT (do-taraf wala) lagao: Stop-loss ₹{x['stop_loss']:,.2f} · Target ₹{x['target']:,.2f}. "
                 "Ek lagte hi doosra apne aap cancel ho jata hai.")
    if cfg.partial_r:
        half = entry + cfg.partial_r * (entry - x["stop_loss"])
        part = max(1, int(x["shares"] * cfg.partial_frac)) if x["shares"] > 1 else 0
        if part:
            steps.append(f"Price ₹{half:,.2f} pahunche to {part} shares bech do (profit lock), aur bache hue shares ka SL ₹{entry:,.2f} (entry) kar do. "
                         f"Bache hue ka target ₹{x['target']:,.2f}.")
        else:
            steps.append(f"Sirf 1 share hai, to aadha nahi bik sakta: price ₹{half:,.2f} pahunche to SL ko ₹{entry:,.2f} (entry) par le aao.")
    steps.append(f"{exit_by:%d %b %Y} tak SL ya target dono na lage to us din bech do (time exit).")
    steps.append("SL kabhi neeche mat khiskana. Target se pehle ghabra ke mat bechna. System ka edge rules follow karne par hi hai.")
    return steps
