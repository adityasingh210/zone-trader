"""Zone Trader app.   Run:  streamlit run app.py   (browser mein khulega)

Market ke time kholo -> "Scan karo" dabao -> app batayega:
kaunsa stock, kitna paisa, abhi lena hai ya order lagana hai, SL, target, kab tak rakhna hai.
"""
from pathlib import Path

import pandas as pd
import streamlit as st

from mtfscan.chart import advanced_fig, equity_chart, weekly_fig
from mtfscan.live import market_state, now_ist
from mtfscan.pipeline import run
from mtfscan.portfolio import simulate_portfolio
from mtfscan import invest as inv

st.set_page_config(page_title="Zone Trader", page_icon="📈", layout="wide")
HERE = Path(__file__).parent
from mtfscan.config import load_dotenv  # noqa: E402

load_dotenv(HERE / ".env")                       # Dhan / Telegram keys from your local .env (never in code)
SIG_ICON = {"BUY NOW": "🟢", "BUY LIMIT": "🟩", "SHORT NOW": "🟣", "SHORT LIMIT": "🟪", "WAIT FOR PRICE": "🟡",
            "SELL / AVOID": "🔴", "AVOID (WEAK FUNDAMENTALS)": "🟥", "DATA CHECK KARO": "⚪", "NO TRADE": "⚫"}


def hold_txt(h, cfg):
    if not h:
        return "aaj tak" if cfg.intraday else f"max {cfg.max_hold_bars} trading din"
    if h["unit"] == "min":
        return f"~{h['median']} min"
    return f"~{h['median']} din"


# ------------------------------------------------------------------ sidebar
with st.sidebar:
    app_mode = st.radio("🔀 Mode chuno", ["💰 Investment (SIP / ETFs)", "📈 Trading (swing)"],
                        help="Investment = lambe time, bina stop-loss. Trading = stocks scan, SL/target.")
    st.divider()
    st.header("⚙️ Settings")
    capital = st.number_input("Kitna paisa (₹) available hai?", min_value=100, value=2000, step=100)
    with st.expander("Advanced"):
        source = st.selectbox("Data source", ["auto", "yahoo", "nse", "dhan"],
                              help="auto = Yahoo + NSE official data cross-check")
        csv_dir = st.text_input("Offline CSV folder (khaali chhodo)", "")
    INVEST = app_mode.startswith("💰")
    if not INVEST:
        risk = st.slider("Ek trade mein max risk (% capital)", 0.5, 5.0, 1.0, 0.5,
                         help="SL lagne par kitna loss chalega. 1% safe. Chhote capital par charges ki wajah se 3–5% chahiye ho sakta hai.")
        style = st.radio("Style", ["10 mein ~6 jeet (High-win + AI)", "Max profit (10 mein ~3 jeet, bade winners)"],
                         help="500 NSE stocks, unseen 2023–26: High-win + AI ~65% trades profit, avg +0.19R. Max profit ~29%, avg +0.21R.")
        mom_share = st.slider("Momentum (monthly) mein kitna % capital", 0, 100, 40, 10) / 100
        gold_share = st.slider("GOLDBEES mein kitna % (fixed, January rebalance)", 0, 50, 20, 5) / 100
        mode = st.radio("Trading type", ["Swing / Delivery", "Intraday (asli data par LOSS — sirf dekhne ke liye)"])
        wl_default = (HERE / "watchlist.txt").read_text() if (HERE / "watchlist.txt").exists() else "RELIANCE\nTCS"
        with st.expander("Watchlist (stocks)"):
            wl = st.text_area("Ek line mein ek stock", wl_default, height=220)
        use_fund = st.checkbox("Fundamentals check", True)
        go_btn = st.button("🔍 Scan karo", type="primary", width="stretch")

# ------------------------------------------------------------------ header
now, state = now_ist(), market_state()
c1, c2 = st.columns([3, 1])
c1.title("💰 Investment Planner" if INVEST else "📈 Zone Trader")
c2.metric("Market", {"OPEN": "🟢 OPEN", "PRE": "🟡 Abhi khulega", "CLOSED": "🔴 BAND"}[state])
c2.caption(f"{now:%a %d %b, %H:%M} IST")

# ================================================================== INVESTMENT MODE
if INVEST:
    st.markdown("""**5 ETFs mein barabar (20% each):** Nifty 50 · Next 50 · Bank · Gold · Nasdaq 100 (US).
Asli data test (2012–26, charges sahit): **~16% saal**, sabse badi girawat **~−19%**. Bina stop-loss, lambe time ke liye.
*Pichhla result guarantee nahi; financial advice nahi.*""")
    refetch = st.button("🔄 ETF prices dobara laao")
    if "etf" not in st.session_state or refetch:
        from mtfscan.config import make_settings
        with st.spinner("ETF prices aa rahe hain..."):
            st.session_state["etf"] = inv.etf_prices(make_settings("swing", use_tuned=False), csv_dir or None, source)
    prices, dip, notes = st.session_state["etf"]
    for n in notes:
        st.caption("⚠️ " + n)
    if len(prices) != len(inv.ETFS):
        st.error("Sab ETF ke prices nahi mile — internet check karo aur 'dobara laao' dabao.")
        st.stop()

    units = inv.load_holdings()
    with st.form("inv_form"):
        st.markdown("**1) Is baar kitna lagana hai?**")
        amt = st.number_input("Amount (₹)", min_value=0, value=int(capital), step=100)
        st.markdown("**2) Aapke paas abhi kitne units hain?** (pehli baar ho to sab 0 chhodo — broker app se dekh ke bharo)")
        cols = st.columns(len(inv.ETFS))
        for c, k in zip(cols, inv.ETFS):
            units[k] = c.number_input(k, min_value=0.0, value=float(units.get(k, 0)), step=1.0)
        submitted = st.form_submit_button("✅ Plan banao", type="primary", width="stretch")
    if submitted:
        inv.save_holdings(units)
        st.session_state["inv_plan"] = (amt, dict(units))

    if "inv_plan" not in st.session_state:
        st.info("Amount aur units bharo, phir **✅ Plan banao** dabao.")
    else:
        amt, units = st.session_state["inv_plan"]
        st.subheader(f"🛒 ₹{amt:,} ka plan — aaj ye kharido")
        pn = inv.plan_new_money(amt, prices, units)
        st.dataframe(pn, hide_index=True, width="stretch")
        st.success(f"Kul lagega: ₹{int(pn['₹'].sum()):,} · bacha: ₹{pn.attrs.get('left', 0):,} (agle mahine ke saath lag jayega)")
        if pn["Kharido (units)"].sum() == 0:
            st.warning("Itne paise mein ek bhi unit nahi aa rahi — amount badhao.")
        st.caption("Broker app (Dhan) mein: ETF search karo → **Delivery / CNC** chuno (MTF nahi!) → Limit order, price = table wala ya thoda upar.")
        st.markdown("**3) Rebalance chahiye?** (sirf tab jab koi ETF 15% se kam ya 25% se zyada ho)")
        need, tbl = inv.rebalance_check(prices, units)
        if need is None:
            st.write("Abhi koi holding nahi — pehli kharid ke baad yahan check hoga.")
        else:
            (st.warning if need else st.success)("Rebalance karo — table ke hisaab se" if need else "Sab theek hai — kuch mat becho, bas SIP chalu rakho")
            st.dataframe(tbl, hide_index=True, width="stretch")

    with st.expander("4) Kab invest karna? Kab nikalna?", expanded=True):
        st.markdown(f"""- **Kab:** har mahine ek fixed date (jo bhi — test mein date se farak ~0.1% hi pada). Salary aate hi lagao.
- Timing test mein *kaam nahi aayi* — bahar-andar hone se return 3.5–5.5% saal **kam** hua.
- Nifty abhi apne 1-saal high se **{dip if dip is not None else '?'}%** neeche. 10%+ neeche ho to chaho to us mahine double lagao (fayda chhota).
- **Stop-loss nahi.** Girawat mein becho mat — wahi time sasta milta hai.
- **Nikalna kab:** jab paisa chahiye (goal) — ya rebalance mein jo bahut chadh gaya uska extra hissa.
- **Tax:** 1 saal se pehle becha to 20%, baad mein 12.5% (1.25 lakh/saal tak gain tax-free).
- MON100 kabhi-kabhi NAV se mehenga hota hai (premium). 2%+ premium ho to us mahine Nasdaq wala paisa baaki 4 mein daal do.""")
    st.stop()

# ================================================================== TRADING MODE
settings_now = (capital, risk, style, mom_share, gold_share, mode, source, use_fund, csv_dir, wl)
if go_btn:
    symbols = [s.split("#")[0].strip() for s in wl.splitlines() if s.split("#")[0].strip()]
    bar = st.progress(0.0, "Shuru...")
    logs = []
    try:
        res = run(tickers=symbols, capital=capital, risk=risk, style="highwin" if style.startswith("10") else "profit",
                  mode="intraday" if mode.startswith("Intraday") else "swing", source=source,
                  no_fundamentals=not use_fund, csv_dir=csv_dir or None, log=logs.append, mom_share=mom_share, gold_share=gold_share,
                  progress=lambda f, t: bar.progress(min(1.0, f), t))
        st.session_state["res"] = res
        st.session_state["res_settings"] = settings_now
        st.session_state["scan_seq"] = st.session_state.get("scan_seq", 0) + 1
    except Exception as e:
        st.error(f"Scan nahi ho paya: {e}")
    bar.empty()
    st.session_state["scan_logs"] = logs

import os
if os.environ.get("ZT_DEMO_CAP"):
    capital = float(os.environ["ZT_DEMO_CAP"])
if os.environ.get("ZT_DEMO_CSV") and "res" not in st.session_state:          # demo: auto-scan offline CSVs
    st.session_state["res"] = run(tickers=[s for s in wl_default.splitlines() if s and not s.startswith("#")],
                                  capital=capital, risk=float(os.environ.get("ZT_DEMO_RISK", risk)),
                                  csv_dir=os.environ["ZT_DEMO_CSV"], no_fundamentals=True, log=lambda *_: None,
                                  journal_dir="/tmp/zt_demo_journal", style="highwin", mom_share=0.5)
res = st.session_state.get("res")
if res and st.session_state.get("res_settings") not in (None, settings_now):
    st.warning("⚠️ Settings badli hain — neeche purane scan ka result hai. Naye settings ke liye **🔍 Scan karo** dobara dabao.")
if st.session_state.get("scan_logs"):
    with st.expander(f"📜 Scan logs ({len(st.session_state['scan_logs'])} lines)"):
        st.code("\n".join(st.session_state["scan_logs"][-300:]), language=None)

if not res:
    st.info("Left side mein apna capital daalo aur **Scan karo** dabao. Swing ke liye market band hone ke baad "
            "(3:45 PM+) ya market ke time — dono chalega. Pehli baar data download mein 2–5 minute lagte hain.")
    st.stop()

cfg, pl, decs = res["cfg"], res["plan"], res["decisions"]
if not decs:
    st.error("Kisi bhi stock ka data nahi aaya — internet / watchlist check karo aur dobara Scan karo.")
    st.stop()
mk = {m.ticker: m for m in res["markets"]}
dk = {d["ticker"]: d for d in decs}
st.caption(f"Data as of {decs[0]['asof']:%d %b %Y %H:%M} · Nifty trend: {res.get('market_trend', '-')} · "
           f"{len(decs)} stocks scan hue · scan time {res['now']:%H:%M}")

# ---- top KPI bar
jr = res.get("journal")
k1, k2, k3, k4 = st.columns(4)
k1.metric("Market", res.get("state", "-"))
k2.metric("Aaj ke zone trades", len(pl["positions"]))
tc, ms, gs = res.get("total_capital", capital), res.get("mom_share", 0) or 0, res.get("gold_share", 0) or 0
k3.metric("Paisa: momentum / zones / gold", f"₹{tc * ms:,.0f} / ₹{tc * (1 - ms - gs):,.0f} / ₹{tc * gs:,.0f}")
if res.get("gold") and res["gold"].get("units") is not None:
    st.info(f"🥇 GOLDBEES: ~{res['gold']['units']} units @ ₹{res['gold']['price']:,.2f} (target ₹{res['gold']['amount']:,}). "
            "Hold karo; har saal January mein momentum / zones / gold ko wapas set % par laao.")
k4.metric("Journal: khule signals", int(jr["status"].isin(["PENDING", "OPEN"]).sum()) if jr is not None and len(jr) else 0)
from mtfscan.journal import drift as _drift  # noqa: E402

dr = _drift(jr, (res.get("stats") or {}).get("LONG", {}).get("avg_r")) if jr is not None and len(jr) else None
if dr and dr["warning"]:
    st.error(f"🚨 Live vs backtest: {dr['note']}")
elif dr and dr["closed"]:
    st.caption(f"📈 Live: {dr['closed']} band trades · jeet {dr['live_win_pct']}% · avg {dr['live_avg_r']:+.2f}R — {dr['note']}")

# ---- views: only the chosen one runs (st.tabs would run all of them on every click)
V_PLAN, V_STOCK, V_REC, V_HELP = "✅ Aaj ka plan", "🔍 Stock deep-dive", "📒 Backtest & record", "❓ Help"
view = st.segmented_control("View", [V_PLAN, V_STOCK, V_REC, V_HELP], default=V_PLAN, key="view",
                            label_visibility="collapsed") or V_PLAN

if view == V_PLAN:
    mo = res.get("momentum")
    rb = res.get("rebalance")
    st.subheader(f"Momentum portfolio — ₹{res.get('total_capital', 0) * res.get('mom_share', 0):,.0f}")
    st.caption("Har mahine ke aakhri dino mein ek baar: pichhle 12 mahine ke sabse strong 10 stocks (200-DMA ke upar) rakho. "
               "Test: 2018–22 ~15%/saal, 2023–26 ~27%/saal — lekin beech mein 48–61% tak girawat aayi. SL nahi hota, mahine mein ek baar list badalti hai.")
    if rb:
        if rb["rebalance_now"]:
            st.success(f"🔁 Rebalance ka time hai (mahina {rb['month_end']:%d %b} ko khatam). Neeche ki list ke hisaab se: "
                       "jo stock list se bahar ho gaya use becho, naye wale kharido, jo dono mein hai use rehne do.")
        else:
            st.info(f"Agla rebalance: {rb['month_end']:%d %b} ke aas-paas ({rb['days_left']} trading din baaki). Tab tak kuch mat badlo.")
    if mo is not None and len(mo):
        show = mo.assign(Stock=mo["ticker"].str.replace(".NS", ""))[["rank", "Stock", "price", "momentum_pct", "above_200dma_pct", "shares", "amount"]]
        show.columns = ["#", "Stock", "Price", "12-mahine return %", "200-DMA se upar %", "Shares", "₹"]
        st.dataframe(show, hide_index=True, width="stretch")
        if (mo["shares"] == 0).any():
            st.warning("Kuch stocks ke liye 1 share bhi nahi aa raha — momentum ke liye ₹50,000+ capital sahi rehta hai.")
    else:
        st.write("Momentum band hai (slider 0%) ya koi stock 200-DMA ke upar nahi.")

if view == V_PLAN:
    bo = res.get("breakouts")
    with st.expander("📈 52-week breakouts (portfolio test mein ~0 — sirf dekhne ke liye)"):
      st.caption("Har trade ka average +0.10/+0.17R dikhta hai, lekin 5–20 stock ke portfolio mein point-in-time test par "
                 "random order se −14% se +11%/saal — median ~0 (README v12). Isliye plan mein nahi.")
      if bo is not None and len(bo):
        b2 = bo.assign(Stock=bo["ticker"].str.replace(".NS", ""))[["Stock", "close", "stop_loss", "ema20", "volume_x", "shares", "amount"]]
        b2.columns = ["Stock", "Aaj close", "Stop-loss", "EMA20 (exit line)", "Volume x avg", "Shares", "₹"]
        st.dataframe(b2, hide_index=True, width="stretch")
      else:
        st.write("Aaj koi breakout nahi.")

# ------------------------------------------------------------------ 1. action plan
if view == V_PLAN:
    orders = [{"Ticker": x["ticker"].replace(".NS", ""), "Strategy": "Zones", "Side": "BUY" if x["side"] == "LONG" else "SELL",
               "Order": "LIMIT" if "LIMIT" in x["signal"] else "MARKET/LIMIT now", "Entry": x["entry"],
               "SL": x["stop_loss"], "T1 (aadha becho, phir SL=entry)": x.get("t1") or "", "T1 qty": x.get("t1_qty") or "",
               "Target (baaki)": x["target"], "Qty": x["shares"], "Product": "Delivery/CNC"}
              for x in pl["positions"]]
    mo_o = res.get("momentum")
    if mo_o is not None and len(mo_o):
        orders += [{"Ticker": str(r["ticker"]).replace(".NS", ""), "Strategy": "Momentum", "Side": "BUY",
                    "Order": "LIMIT (rebalance din)", "Entry": round(float(r["price"]), 2), "SL": "",
                    "T1 (aadha becho, phir SL=entry)": "", "T1 qty": "", "Target (baaki)": "",
                    "Qty": int(r["shares"]), "Product": "Delivery/CNC"} for _, r in mo_o[mo_o["shares"] > 0].iterrows()]
    if orders:
        st.download_button("📥 Aaj ke orders CSV download karo", pd.DataFrame(orders).to_csv(index=False).encode("utf-8"),
                           file_name=f"orders_{res['now']:%Y%m%d}.csv", mime="text/csv", key="orders_csv")
    st.subheader(f"Zones plan — ₹{pl['capital']:,.0f}")
    with st.expander("🧩 Poora paisa ek nazar mein (momentum + zones/breakout + cash, sector-wise)"):
        funds = res.get("funds", {})
        sec = lambda tk: ((funds.get(tk).metrics or {}).get("sector") if funds.get(tk) is not None else None) or "Unknown"
        rows = []
        mo_df = res.get("momentum")
        if mo_df is not None and len(mo_df):
            for _, r in mo_df[mo_df["shares"] > 0].iterrows():
                tk = str(r["ticker"]); tk = tk if tk.endswith(".NS") else tk + ".NS"
                rows.append({"Strategy": "Momentum", "Stock": tk.replace(".NS", ""), "₹": round(float(r["amount"])), "Sector": sec(tk)})
        for x in pl["positions"]:
            rows.append({"Strategy": "Zones/Breakout", "Stock": x["ticker"].replace(".NS", ""), "₹": x["amount"], "Sector": sec(x["ticker"])})
        total = res.get("total_capital", capital)
        used = sum(r["₹"] for r in rows)
        rows.append({"Strategy": "Cash", "Stock": "—", "₹": round(max(0, total - used)), "Sector": "—"})
        cp = pd.DataFrame(rows)
        st.dataframe(cp, hide_index=True, width="stretch")
        bysec = cp[cp["Strategy"] != "Cash"].groupby("Sector")["₹"].sum().sort_values(ascending=False)
        if len(bysec):
            st.bar_chart((bysec / max(total, 1) * 100).rename("% capital"), height=200)
            if (bysec / max(total, 1)).max() > 0.30:
                st.warning("Ek sector mein 30% se zyada paisa ja raha hai — chaho to ek position chhod do.")
    shown = pl["positions"]
    if not shown and pl.get("alternative"):
        st.warning(" ".join(pl["notes"]))
        st.markdown("#### Zyada risk wala option (sochke lena)")
        shown = pl["alternative"]
    elif not shown:
        st.success("Aaj koi trade nahi. **Paisa cash mein rakho** — ye bhi ek decision hai.")
        for n in pl["notes"]:
            st.caption(n)
    for x in shown:
        d, m = dk[x["ticker"]], mk[x["ticker"]]
        with st.container(border=True):
            st.markdown(f"### {SIG_ICON.get(x['signal'], '')} {x['ticker'].replace('.NS', '')} — {x['signal']}")
            a, b, c, e, f = st.columns(5)
            a.metric("Kitna lagana", f"₹{x['amount']:,}", f"{x['pct']:g}% · {x['shares']} shares", delta_color="off")
            b.metric("Entry", f"₹{x['entry']:,.2f}", f"live ₹{x['live_price']:,.2f}" if x.get("live_price") else None, delta_color="off")
            c.metric("Stop-loss", f"₹{x['stop_loss']:,.2f}", f"-₹{x['max_loss']:,} max", delta_color="inverse")
            e.metric("Target", f"₹{x['target']:,.2f}", f"+₹{x['max_profit']:,}")
            f.metric("Kitna time", hold_txt(x["hold"], cfg))
            sm = x.get("size_mult", 1.0)
            if sm != 1.0:
                st.caption(f"📏 Size **{sm:g}x** normal risk — " + ("AI ko ye setup pichhle best-third jaisa lagta hai"
                           if sm > 1 else "AI score kam-wale third mein hai, isliye chhota position"))
            st.markdown("**Ye karo:**")
            st.markdown("\n".join(f"{i}. {s}" for i, s in enumerate(x["steps"], 1)))
            with st.expander("🤔 Kyun? (reasons)"):
                if x["probability"]:
                    st.write(f"Pichhle aise trades mein ~**{x['probability']:.0%}** profit mein band hue · "
                             f"Reward:Risk **{x['rr']}** · average expected **₹{x['expected_rs']:+,.0f}** (charges ke baad, lambe time ka average)")
                st.write(x["explain"])
                if x.get("fund"):
                    st.write(f"Fundamentals: **{x['fund'].summary()}**" + (f" — {'; '.join(x['fund'].flags)}" if x["fund"].flags else ""))
                for t, pts in x["reasons"]:
                    st.write(f"{'✅' if pts > 0 else '❌' if pts < 0 else '➖'} {t} ({pts:+g})")
                st.caption(" · ".join(d.get("data_notes") or []))
            if st.toggle("📈 Chart dekho", key=f"plan_chart_{x['ticker']}"):      # built only when switched on
                st.plotly_chart(advanced_fig(m, d, x), width="stretch", key=f"plan_adv_{x['ticker']}")
                st.plotly_chart(weekly_fig(m, d), width="stretch", key=f"plan_wk_{x['ticker']}")
    if pl["positions"]:
        st.info(f"💵 Cash rakho: ₹{pl['cash']:,} ({pl['cash_pct']:g}%)")
        for n in pl["notes"]:
            st.caption(n)

# ------------------------------------------------------------------ 2. watchlist
if view == V_PLAN:
    st.subheader("🟡 In par nazar rakho (setup achha hai, price abhi door)")
    w = [d for d in decs if d["signal"] in ("WAIT FOR PRICE", "BUY LIMIT") and d["plan"]]
    if w:
        df = pd.DataFrame([{"Stock": d["ticker"].replace(".NS", ""), "Abhi price": round(d["price"], 2),
                            "Entry (alert yahan)": d["plan"]["entry"], "Door (%)": d["plan"]["dist_pct"],
                            "SL": d["plan"]["stop_loss"], "Target": d["plan"]["target"], "R:R": d["plan"]["rr"],
                            "Fundamentals": d["fund"].grade if d.get("fund") else "-"} for d in w]).sort_values("Door (%)")
        st.dataframe(df, width="stretch", hide_index=True)
        st.caption("Broker app mein 'Entry' price par price-alert laga do. Alert aaye to app dobara scan karo.")
    else:
        st.write("Abhi koi nahi.")

# ------------------------------------------------------------------ 3. all stocks
if view == V_STOCK:
    order = {k: i for i, k in enumerate(SIG_ICON)}
    rows = sorted(decs, key=lambda d: order.get(d["signal"], 99))
    df = pd.DataFrame([{"": SIG_ICON.get(d["signal"], ""), "Stock": d["ticker"].replace(".NS", ""), "Signal": d["signal"],
                        "Price": round(d["price"], 2), "Entry": d["plan"]["entry"] if d["plan"] else None,
                        "SL": d["plan"]["stop_loss"] if d["plan"] else None, "Target": d["plan"]["target"] if d["plan"] else None,
                        f"{cfg.tf_names[cfg.tfs[2]]}": d["trends"][cfg.tfs[2]], f"{cfg.tf_names[cfg.tfs[1]]}": d["trends"][cfg.tfs[1]],
                        "Fundamentals": d["fund"].grade if d.get("fund") else "-"} for d in rows])
    st.dataframe(df, width="stretch", hide_index=True, height=360)
    pick = st.selectbox("Chart dekhne ke liye stock chuno", [d["ticker"] for d in rows])
    if pick:
        d, m = dk[pick], mk[pick]
        st.write(f"**{d['signal']}** — {d['explain']}")
        st.plotly_chart(advanced_fig(m, d), width="stretch", key=f"all_adv_{pick}")
        st.plotly_chart(weekly_fig(m, d), width="stretch", key=f"all_wk_{pick}")
        if d.get("fund"):
            with st.expander("Fundamentals checklist"):
                st.dataframe(pd.DataFrame([{"": {"PASS": "✅", "FAIL": "❌", "NA": "➖"}[c.status], "Check": c.name,
                                            "Value": c.value, "Rule": c.rule, "Matlab": c.why} for c in d["fund"].checks]),
                             hide_index=True, width="stretch")

# ------------------------------------------------------------------ 4. record
if view == V_REC:
    st.subheader("Backtest — in rules ne pichhle saalon mein kya kiya")
    for side, s in res["stats"].items():
        a, b, c, e = st.columns(4)
        a.metric(f"{side} trades", s["trades"])
        b.metric("Win rate", f"{s['win_rate']}%")
        c.metric("Avg per trade", f"{s['avg_r']:+.2f} R")
        e.metric("Worst drawdown", f"{s['max_drawdown_r']} R")
        st.caption("Ye saare backtest trades ek line mein jodne ka hisaab hai (R mein). Aapke ₹ ka asli simulation neeche hai.")
    t = res["trades"]
    if not t.empty:
        st.plotly_chart(equity_chart(t), width="stretch", key="equity")
    mt = res["model"].metrics if res.get("model") else {}
    if mt.get("gate_years"):
        st.subheader("AI filter ka saal-dar-saal test (har saal sirf pichhle saalon se seekh ke)")
        gy = pd.DataFrame(mt["gate_years"]).rename(columns={"year": "Saal", "rules_n": "Rules trades", "rules_win": "Rules jeet %",
                                                             "rules_r": "Rules avg R", "ai_n": "AI trades", "ai_win": "AI jeet %", "ai_r": "AI avg R"})
        st.dataframe(gy, hide_index=True, width="stretch")
        st.caption(f"AI ne {mt['gate_beats_years']} / {mt['gate_n_years']} saal mein rules ko hara diya. "
                   f"AI-picked trades: jeet {mt.get('gate_win')}%, avg {mt.get('gate_avg_r')} R.")

    st.subheader("Aapke paise par simulation (pichhle 3 saal, charges sahit)")
    if not t.empty:
        k = cfg.max_positions if capital >= 10000 else 1
        start = (pd.to_datetime(t["date"]).max() - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
        sk = (st.session_state.get("scan_seq", 0), capital, risk, k, start)
        if st.session_state.get("sim_key") != sk:          # heavy: only recompute when inputs change
            st.session_state["sim"] = simulate_portfolio(t, capital, risk, k, cfg.cost_pct, cfg.dp_charge,
                                                         2 if cfg.partial_r else 1, start=start)
            st.session_state["sim_key"] = sk
        sim = st.session_state["sim"]
        if sim["trades"]:
            a, b, c, e, f = st.columns(5)
            a.metric("₹ shuru → ab", f"₹{capital:,.0f} → ₹{sim['final']:,.0f}", f"{sim['cagr_pct']:+.1f}%/saal")
            b.metric("Trades / jeet", f"{sim['trades']} / {sim['win_rate']}%")
            c.metric("Profit wale mahine", f"{sim['green_months_pct']}%")
            e.metric("Sabse bura mahina", f"₹{sim['worst_month']:,.0f}")
            f.metric("Sabse badi girawat", f"{sim['max_drawdown_pct']}%")
            mo = sim["monthly"].copy(); mo.index = mo.index.astype(str)
            st.bar_chart(mo, height=220)
            st.caption(f"{k} stock(s) ek saath, risk {risk:g}%/trade. Sirf ek possible raasta — trades kaunse milte, us par result kaafi badal sakta hai.")
        else:
            st.write("Is capital/risk par koi trade possible nahi tha (charges ya share price ki wajah se).")

    if st.toggle("🧩 Multi-alpha portfolio test (zones + momentum + breakout, pichhle 3 saal)", key="ma_toggle"):
        from mtfscan.multi_alpha import combine, correlation, metrics, momentum_sleeve, trade_sleeve
        from mtfscan.strategies import breakout as bo_trades
        if st.session_state.get("ma_key") != st.session_state.get("scan_seq", 0):
            with st.spinner("Teeno strategies ek saath chala raha hoon..."):
                dl = {m.ticker: m.tfs["D"] for m in res["markets"] if not m.ticker.startswith("^")}
                closes = pd.DataFrame({k: v["Close"] for k, v in dl.items()}).sort_index()
                start = (closes.index.max() - pd.DateOffset(years=3)).strftime("%Y-%m-%d")
                mdl = res.get("model")
                zt = mdl.picked_oos if (mdl is not None and mdl.picked_oos is not None) else \
                    t[(t["side"] == "LONG") & t["passes_rules"]] if not t.empty else pd.DataFrame()
                zt = zt.assign(score=zt["p_oos"]) if "p_oos" in zt else zt
                bt = pd.DataFrame([x for k, v in dl.items() for x in bo_trades(v, k)])
                C0 = 100000
                sl = {}
                if len(zt):
                    sl["Zones (AI)"] = trade_sleeve(zt, closes, C0, 1, 5, start=start, sells_per_trade=2 if cfg.partial_r else 1)
                sl["Momentum"] = momentum_sleeve(closes, C0, top_n=10, start=start)
                if len(bt):
                    sl["Breakout"] = trade_sleeve(bt, closes, C0, 1, 5, start=start)
                half = {k: v / 2 for k, v in sl.items() if k in ("Zones (AI)", "Momentum")}
                rows = [{"Portfolio": k, **metrics(v)} for k, v in sl.items()]
                if len(half) == 2:
                    combo = combine(half)
                    rows.append({"Portfolio": "50% Zones + 50% Momentum", **metrics(combo)})
                    sl["50/50 combo"] = combo
                st.session_state["ma"] = (pd.DataFrame(rows), correlation({k: v for k, v in sl.items() if k != "50/50 combo"}),
                                          pd.concat(sl, axis=1).ffill() / 1000)
                st.session_state["ma_key"] = st.session_state.get("scan_seq", 0)
        tbl, corr, curves = st.session_state["ma"]
        st.dataframe(tbl, hide_index=True, width="stretch")
        st.line_chart(curves, height=280, y_label="₹1 lakh → (hazaar ₹)")
        st.caption("Correlation (roz ke returns) — 1 = saath chalte, 0 = alag. Kam correlation = asli diversification.")
        st.dataframe(corr, width="stretch")
        st.caption("Ye sirf aapki watchlist par, aaj ke stocks ke saath (survivorship bias) aur ek hi trade-order — README mein "
                   "point-in-time 1,269 stocks ka imaandar test hai: breakout portfolio mein ~0 (kismat), 50/50 zones+momentum "
                   "return zyada lekin girawat −37 to −48%.")

    st.subheader("Live track record (system ke pichhle signals ka asli result)")
    j = res["journal"]
    if len(j):
        done = j[j["status"].isin(["WIN", "LOSS", "TIME-EXIT"])]
        a, b, c = st.columns(3)
        a.metric("Signals", len(j))
        b.metric("Poore hue", len(done))
        c.metric("Avg result", f"{pd.to_numeric(done['r']).mean():+.2f} R" if len(done) else "-")
        st.dataframe(j.sort_values("signal_time", ascending=False).head(50), width="stretch", hide_index=True)
    else:
        st.write("Abhi koi record nahi — har scan ke signals yahan jud-te jayenge.")

# ------------------------------------------------------------------ 5. help
if view == V_HELP:
    st.markdown("""
**Roz ka tareeka (swing):**
1. Market ke time ya 3:45 PM ke baad app kholo → **Scan karo**.
2. *Aaj kya karna hai* tab mein jo steps likhe hain wahi karo — order type, price, SL, target.
3. Order fill hote hi **OCO GTT** (SL + target dono) lagao. Phir roz dekhne ki zaroorat nahi.
4. *Watchlist* ke stocks par broker app mein price alert lagao.

**Shabd:** *Entry* = jis price par kharidna · *SL* = jahan galat saabit hue, bech do · *Target* = jahan profit book ·
*R* = ek trade ka risk (Entry − SL) · *GTT/Forever order* = kai din tak valid order · *OCO* = SL aur target dono, ek lage to doosra cancel.

**Charts:** green/red dabbe = demand/supply zones (gehra rang = bada timeframe) · neeli/narangi/baingani lines = EMA 20/50/200 ·
RSI 70 ke upar = bahut chadha, 30 ke neeche = bahut gira · Delivery % = kitne shares asli mein ghar le jaaye gaye.

⚠️ Probability hai, guarantee nahi. Har trade mein SL. Financial advice nahi.
""")
