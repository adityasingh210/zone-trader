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


def _hold(h) -> str:
    """Typical holding time from the backtest: {'unit': 'day'|'min', 'median': n, ...} -> '~n din · '."""
    try:
        if isinstance(h, dict) and h.get("median") is not None:
            return f"~{int(h['median'])} {'min' if h.get('unit') == 'min' else 'din'} hold · "
        if isinstance(h, (int, float)):
            return f"~{int(h)} din hold · "
    except (TypeError, ValueError):
        pass
    return ""


def digest(res, journal_df=None) -> str:
    cfg, pl = res["cfg"], res["plan"]
    now = res.get("now")
    total = res.get("total_capital", pl["capital"])
    ms = res.get("mom_share", 0) or 0
    gs = res.get("gold_share", 0) or 0
    L = [f"<b>📊 Zone Trader — {now:%a %d %b %Y, %H:%M} IST</b>" if now is not None else "<b>📊 Zone Trader</b>",
         f"Market: {_e(res.get('state', '?'))} · Capital ₹{total:,.0f} = momentum {ms:.0%} / zones {1 - ms - gs:.0%}"
         + (f" / gold {gs:.0%}" if gs else ""), ""]

    od = res.get("order_diff")
    if od is not None:
        L.append("<b>🧾 Dhan mein aaj sirf ye karo</b> (pichhle message se farak)")
        names = {"entry": "entry", "stop_loss": "SL", "target": "T", "shares": "qty"}
        for d in od:
            t, n = _e(d["ticker"]), d["now"]
            if d["action"] == "NEW":
                t1 = f" · T1 {n['t1']:,.2f} ({n['t1_qty']})" if n.get("t1") else ""
                L.append(f"➕ <b>{t}</b> naya order: BUY {n['shares']} @ {n['entry']:,.2f} · SL {n['stop_loss']:,.2f}{t1} · T {n['target']:,.2f}")
            elif d["action"] == "MODIFY":
                ch = ", ".join(f"{names[k]} {o:,.2f} → {v:,.2f}" if k != "shares" else f"qty {o} → {v}"
                               for k, o, v in d["changes"])
                L.append(f"✏️ <b>{t}</b> order badlo: {ch}")
            elif d["action"] == "CANCEL":
                L.append(f"❌ <b>{t}</b> order cancel karo (aaj list mein nahi; agar already bhar gaya ho toh SL/target rehne do)")
            else:
                L.append(f"✅ {t}: kuch mat karo (same)")
        if not od:
            L.append("• Kuch nahi badla, koi order nahi.")
        L.append("")

    L.append("<b>✅ Aaj ke zone trades</b>")
    if pl["positions"]:
        for x in pl["positions"]:
            t1 = (f" · T1 {x['t1']:,.2f} par {x['t1_qty']} becho, phir SL = entry" if x.get("t1") and x.get("t1_qty") else "")
            dist = f" (abhi {x['dist_pct']:.1f}% door)" if x.get("dist_pct") is not None else ""
            L.append(f"• <b>{_e(x['ticker'].replace('.NS', ''))}</b> {_e(x['signal'])} · entry {x['entry']:,.2f}{dist} · "
                     f"SL {x['stop_loss']:,.2f}{t1} · T {x['target']:,.2f} (baaki) · qty {x['shares']} (₹{x['amount']:,}) · "
                     f"{_hold(x.get('hold'))}{_e(x.get('sector') or 'Unknown')} · jeet ~{x['probability'] * 100 if x['probability'] <= 1 else x['probability']:.0f}%")
    else:
        L.append("• Koi nahi — cash mein raho." + (f" ({_e(pl['notes'][0])})" if pl.get("notes") else ""))
    if pl.get("held"):
        L.append(f"• Pehle se khule (dobara recommend nahi): {_e(', '.join(pl['held']))}")

    mo, rb = res.get("momentum"), res.get("rebalance")
    if mo is not None and len(mo):
        when = "AAJ REBALANCE KARO" if rb and rb.get("rebalance_now") else (f"agla rebalance {rb['month_end']:%d %b}" if rb else "")
        L += ["", f"<b>🚀 Momentum ({_e(when)})</b>"]
        buy = mo[mo["shares"] > 0].head(10)
        for _, r in buy.iterrows():
            L.append(f"• {_e(str(r['ticker']).replace('.NS', ''))}: {int(r['shares'])} shares (₹{r['amount']:,.0f})")
        if len(buy) < min(len(mo), 10):
            L.append(f"• {min(len(mo), 10) - len(buy)} top stocks mein 1 share bhi nahi aata — momentum ke liye ₹50k+ chahiye.")

    gd = res.get("gold")
    if gd:
        L += ["", f"<b>🥇 Gold ({gs:.0%} fixed)</b>"]
        if gd.get("units") is not None:
            L.append(f"• {_e(gd['ticker'])}: ~{gd['units']} units @ ₹{gd['price']:,.2f} = ₹{gd['units'] * gd['price']:,.0f} "
                     f"(target ₹{gd['amount']:,}). Bas hold karo — roz kuch nahi karna.")
        else:
            L.append(f"• {_e(gd['ticker'])}: target ₹{gd['amount']:,} (aaj price nahi mila).")
        now_ist = pd.Timestamp.now("Asia/Kolkata")
        if now_ist.month == 1:
            L.append(f"• 📅 <b>JANUARY REBALANCE</b>: total paisa dekho, phir momentum {ms:.0%} / zones {1 - ms - gs:.0%} / "
                     f"gold {gs:.0%} par wapas laao (gold zyada ho toh kuch becho, kam ho toh khareedo).")
        else:
            L.append("• Agla gold/allocation rebalance: January (saal mein ek baar).")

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
            et = pd.to_datetime(closed_today["exit_time"], errors="coerce")
            if getattr(et.dt, "tz", None) is not None:
                et = et.dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
            today_ist = pd.Timestamp.now("Asia/Kolkata").tz_localize(None).normalize()   # GitHub runners are on UTC
            recent = closed_today[et >= today_ist - pd.Timedelta(days=3)]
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
    """Telegram. Returns 'printed' / 'sent' / 'skipped: ...' / 'failed: ...'. Never raises."""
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
    parts = split(text)
    for i, part in enumerate(parts):
        try:
            r = post(f"https://api.telegram.org/bot{token}/sendMessage",
                     {"chat_id": chat_id, "text": part, "parse_mode": "HTML", "disable_web_page_preview": "true"})
        except Exception as e:                      # network down etc. -> report, don't crash the scan
            return f"failed: part {i + 1}/{len(parts)} ({type(e).__name__}); {i} bheje gaye"
        if getattr(r, "status_code", 200) != 200:
            return f"failed: part {i + 1}/{len(parts)} Telegram error {getattr(r, 'status_code', '?')}; {i} bheje gaye"
    return f"sent ({len(parts)} part{'s' if len(parts) > 1 else ''})"


def send_email(text: str, dry_run=False, smtp_factory=None) -> str:
    """Gmail (or any SMTP over SSL). Needs EMAIL_USER, EMAIL_APP_PASSWORD (Gmail 'App password', NOT your
    normal password), EMAIL_TO. Optional EMAIL_SMTP (default smtp.gmail.com) / EMAIL_PORT (465)."""
    user, pwd, to = (os.environ.get(k) for k in ("EMAIL_USER", "EMAIL_APP_PASSWORD", "EMAIL_TO"))
    if dry_run:
        return "preview (upar wala text hi jayega)" if user and to else "skipped: EMAIL_* set nahi hain"
    if not (user and pwd and to):
        return "skipped: EMAIL_USER / EMAIL_APP_PASSWORD / EMAIL_TO set nahi hain"
    import smtplib
    from email.mime.text import MIMEText

    first = text.split("\n", 1)[0]
    subject = html.unescape(first.replace("<b>", "").replace("</b>", ""))[:120]
    msg = MIMEText("<div style='font-family:sans-serif;font-size:14px'>" + text.replace("\n", "<br>") + "</div>", "html", "utf-8")
    msg["Subject"], msg["From"], msg["To"] = subject, user, to
    try:
        make = smtp_factory or (lambda: smtplib.SMTP_SSL(os.environ.get("EMAIL_SMTP", "smtp.gmail.com"),
                                                         int(os.environ.get("EMAIL_PORT", "465")), timeout=30))
        with make() as s:
            s.login(user, pwd)
            s.sendmail(user, [x.strip() for x in to.split(",") if x.strip()], msg.as_string())
    except Exception as e:
        return f"failed: {type(e).__name__}"
    return "sent"


def send_all(text: str, dry_run=False) -> dict:
    """Every channel that is configured gets the digest; the rest are skipped. Never raises."""
    return {"Telegram": send(text, dry_run=dry_run), "Email": send_email(text, dry_run=dry_run)}
