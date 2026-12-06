"""Telegram daily digest.

Setup (once):
  1. Telegram mein @BotFather -> /newbot -> token milega.
  2. Apne bot ko koi bhi message bhejo, phir browser mein kholo:
     https://api.telegram.org/bot<TOKEN>/getUpdates  -> "chat":{"id": ...} wala number = chat id.
  3. Ye dono ENVIRONMENT VARIABLES mein rakho (code/repo mein kabhi nahi):
       TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID      (.env.example dekho; .env git mein nahi jaata)
"""
import html
import os

import pandas as pd

LIMIT = 4096


def _e(x):
    return html.escape(str(x))


def digest(res, journal_df=None) -> str:
    cfg, pl = res["cfg"], res["plan"]
    now = res.get("now")
    total = res.get("total_capital", pl["capital"])
    ms = res.get("mom_share", 0) or 0
    L = [f"<b>📊 Zone Trader — {now:%a %d %b %Y, %H:%M} IST</b>" if now is not None else "<b>📊 Zone Trader</b>",
         f"Market: {_e(res.get('state', '?'))} · Capital ₹{total:,.0f} = momentum {ms:.0%} / zones {1 - ms:.0%}", ""]

    L.append("<b>✅ Aaj ke zone trades</b>")
    if pl["positions"]:
        for x in pl["positions"]:
            L.append(f"• <b>{_e(x['ticker'].replace('.NS', ''))}</b> {_e(x['signal'])} · entry {x['entry']:,.2f} · "
                     f"SL {x['stop_loss']:,.2f} · T {x['target']:,.2f} · qty {x['shares']} (₹{x['amount']:,}) · "
                     f"{_e(x.get('sector') or 'Unknown')} · jeet ~{x['probability'] * 100 if x['probability'] <= 1 else x['probability']:.0f}%")
    else:
        L.append("• Koi nahi — cash mein raho." + (f" ({_e(pl['notes'][0])})" if pl.get("notes") else ""))

    mo, rb = res.get("momentum"), res.get("rebalance")
    if mo is not None and len(mo):
        when = "AAJ REBALANCE KARO" if rb and rb.get("rebalance_now") else (f"agla rebalance {rb['month_end']:%d %b}" if rb else "")
        L += ["", f"<b>🚀 Momentum ({_e(when)})</b>"]
        buy = mo[mo["shares"] > 0].head(10)
        for _, r in buy.iterrows():
            L.append(f"• {_e(str(r['ticker']).replace('.NS', ''))}: {int(r['shares'])} shares (₹{r['amount']:,.0f})")
        if len(buy) < min(len(mo), 10):
            L.append(f"• {min(len(mo), 10) - len(buy)} top stocks mein 1 share bhi nahi aata — momentum ke liye ₹50k+ chahiye.")

    j = journal_df if journal_df is not None else res.get("journal")
    if j is not None and len(j):
        op = j[j["status"].isin(["PENDING", "OPEN"])]
        if len(op):
            last = {m.ticker: float(m.base["Close"].iloc[-1]) for m in res.get("markets", [])}
            L += ["", "<b>📂 Journal: system ke khule signals</b> (PENDING = limit order abhi nahi bhara)"]
            for _, r in op.iterrows():
                px = last.get(r["ticker"])
                risk = abs(r["entry"] - r["stop_loss"]) or 1e-9
                d = 1 if r["side"] == "LONG" else -1
                ur = f" · abhi {px:,.2f} ({d * (px - r['entry']) / risk:+.2f}R)" if px and r["status"] == "OPEN" else ""
                L.append(f"• {_e(r['ticker'].replace('.NS', ''))} {_e(r['status'])} · entry {r['entry']:,.2f} · "
                         f"SL {r['stop_loss']:,.2f} · T {r['target']:,.2f}{ur}")
        closed_today = j[j["status"].isin(["WIN", "LOSS", "TIME-EXIT"])]
        if len(closed_today) and "exit_time" in j:
            recent = closed_today[pd.to_datetime(closed_today["exit_time"]) >= pd.Timestamp.now().normalize() - pd.Timedelta(days=3)]
            for _, r in recent.iterrows():
                L.append(f"• 🔔 {_e(r['ticker'].replace('.NS', ''))} band: {_e(r['status'])} {float(r['r']):+.2f}R")
        from .journal import drift

        bt = (res.get("stats") or {}).get("LONG", {}).get("avg_r")
        dr = drift(j, bt)
        L += ["", f"<b>📈 Live vs backtest</b>: {dr['closed']} band trades"
                  + (f" · jeet {dr['live_win_pct']}% · avg {dr['live_avg_r']:+.2f}R" if dr["closed"] else "")
                  + (f" (backtest {bt:+.2f}R)" if bt is not None else ""), _e(dr["note"])]
    L += ["", "<i>Delivery/CNC chunna, MTF nahi. Financial advice nahi.</i>"]
    return "\n".join(L)


def split(text: str, limit: int = LIMIT):
    """Telegram allows 4096 chars per message: split on line breaks."""
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            parts.append(line[:limit]); line = line[limit:]
        if len(cur) + len(line) + 1 > limit:
            parts.append(cur); cur = ""
        cur = f"{cur}\n{line}" if cur else line
    if cur:
        parts.append(cur)
    return parts


def send(text: str, dry_run=False, token=None, chat_id=None, post=None) -> str:
    """Returns 'printed' / 'sent' / 'skipped: ...'. Never raises for missing setup."""
    if dry_run:
        print(text)
        return "printed"
    token = token or os.environ.get("TELEGRAM_BOT_TOKEN")
    chat_id = chat_id or os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        return "skipped: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID set nahi hain"
    if post is None:
        from .sources import _http

        post = lambda url, data: _http().post(url, data=data, timeout=30)
    for part in split(text):
        r = post(f"https://api.telegram.org/bot{token}/sendMessage",
                 {"chat_id": chat_id, "text": part, "parse_mode": "HTML", "disable_web_page_preview": "true"})
        if getattr(r, "status_code", 200) != 200:
            return f"skipped: Telegram error {getattr(r, 'status_code', '?')}"
    return "sent"
