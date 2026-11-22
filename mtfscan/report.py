"""Beginner-friendly HTML report."""
import html

SIG_COLOR = {"BUY NOW": "#0a7d32", "BUY LIMIT": "#2e9d4f", "SHORT NOW": "#6a1b9a", "SHORT LIMIT": "#8e44ad",
             "WAIT FOR PRICE": "#b8860b", "DATA CHECK KARO": "#555",
             "SELL / AVOID": "#c62828", "AVOID (WEAK FUNDAMENTALS)": "#8e3b3b", "NO TRADE": "#777"}
SIG_ORDER = {"BUY NOW": 0, "SHORT NOW": 0, "BUY LIMIT": 1, "SHORT LIMIT": 1, "SELL / AVOID": 2,
             "WAIT FOR PRICE": 3, "DATA CHECK KARO": 4, "AVOID (WEAK FUNDAMENTALS)": 4, "NO TRADE": 5}
GRADE_COLOR = {"STRONG": "#0a7d32", "OK": "#b8860b", "WEAK": "#c62828", "UNKNOWN": "#777"}
ICON = {"PASS": "<span class='pos'>✔</span>", "FAIL": "<span class='neg'>✘</span>", "NA": "<span class='neu'>–</span>"}


def _fund_block(f, open_=False):
    if f is None:
        return "<p class='small'>Fundamentals check band hai.</p>"
    m = f.metrics
    col = GRADE_COLOR[f.grade]
    name = f" — {E(m.get('name'))}" if m.get("name") else ""
    sector = f" · {E(m.get('sector'))}" if m.get("sector") else ""
    rows = "".join(f"<tr><td>{ICON[c.status]}</td><td class='l'>{E(c.group)}</td><td class='l'><b>{E(c.name)}</b></td>"
                   f"<td>{E(c.value)}</td><td class='l small'>{E(c.rule)}</td><td class='l small'>{E(c.why)}</td></tr>"
                   for c in f.checks)
    flags = "".join(f"<li class='neg'>{E(x)}</li>" for x in f.flags)
    return (f"<div class='step'><div class='sh'>1. Fundamentals{name}{sector}"
            f" <span class='sig' style='background:{col}'>{E(f.summary())}</span></div>"
            + (f"<ul>{flags}</ul>" if flags else "")
            + f"<details{' open' if open_ else ''}><summary>Checklist dekho</summary><table class='ft'>"
              f"<tr><th></th><th>Group</th><th>Check</th><th>Value</th><th>Rule</th><th>Matlab</th></tr>{rows}</table></details></div>")

E = lambda v: html.escape("" if v is None else str(v))


def _pct(p):
    return "-" if p is None else f"{p:.0%}"


def _hold(h, cfg):
    if not h:
        lim = "aaj ke session tak" if cfg.intraday else f"max {cfg.max_hold_bars} trading days"
        return f"pata nahi ({lim})"
    if h["unit"] == "min":
        f = lambda m: f"{m // 60}h{m % 60:02d}m" if m >= 60 else f"{m}m"
        return f"~{f(h['median'])} ({f(h['low'])}–{f(h['high'])})"
    return f"~{h['median']} din ({h['low']}–{h['high']})"


def _pos_card(x, cfg):
    col = SIG_COLOR.get(x["signal"], "#0a7d32")
    act = {"BUY NOW": "Abhi kharido", "BUY LIMIT": f"₹{x['entry']:,.2f} par limit BUY order lagao",
           "SHORT NOW": "Abhi short karo (intraday)", "SHORT LIMIT": f"₹{x['entry']:,.2f} par limit SELL (short)"}[x["signal"]]
    grid = [("Kitna lagana", f"{x['pct']:g}% · ₹{x['amount']:,} · {x['shares']} share"), ("Entry", f"₹{x['entry']:,.2f}"),
            ("Stop-loss (yahan bech do)", f"₹{x['stop_loss']:,.2f}"), ("Target (yahan profit book)", f"₹{x['target']:,.2f}"),
            ("Kitna time rakhna", _hold(x["hold"], cfg)), ("SL lage to max loss", f"₹{x['max_loss']:,} ({x['max_loss_pct']:g}% capital)"),
            ("Target lage to profit", f"₹{x['max_profit']:,}"),
            ("Average expected (charges ke baad)", f"₹{x['expected_rs']:+,.0f}")]
    rs = "".join(f"<li><span class='{'pos' if pts > 0 else 'neg' if pts < 0 else 'neu'}'>{pts:+g}</span> {E(t)}</li>"
                 for t, pts in x["reasons"])
    f = x.get("fund")
    fl = f"<p><b>Fundamentals:</b> {E(f.summary())}" + (f" — {E('; '.join(f.flags))}" if f and f.flags else "") + "</p>" if f else ""
    prob = f"<p>Pichhle aise trades mein se ~{x['probability']:.0%} profit mein band hue. Reward:Risk {x['rr']}.</p>" if x["probability"] else ""
    return (f"<div class='card' style='border-left-color:{col}'><div class='hd'><b>{E(x['ticker'])}</b>"
            f"<span class='sig' style='background:{col}'>{E(act)}</span></div>"
            "<div class='grid'>" + "".join(f"<div><span>{E(k)}</span><b>{E(v)}</b></div>" for k, v in grid) + "</div>"
            + ("<ol class='steps'>" + "".join(f"<li>{E(st)}</li>" for st in x.get("steps", [])) + "</ol>" if x.get("steps") else "")
            + f"<details><summary>Kyun? (reason dekhne ke liye click karo)</summary>{prob}<p>{E(x['explain'])}</p>{fl}"
            f"<ul>{rs}</ul><p class='small'>Exit rule: SL ya target jo pehle aaye. "
            + ("3:15 PM tak band karna hai." if cfg.intraday else f"{cfg.max_hold_bars} trading din mein dono na lage to bech do.")
            + "</p></details></div>")


def plan_html(pl, cfg) -> str:
    if pl is None:
        return ""
    h = f"<h2>Aaj ka plan — ₹{pl['capital']:,.0f}</h2>"
    if pl["positions"]:
        h += "".join(_pos_card(x, cfg) for x in pl["positions"])
    h += (f"<div class='card' style='border-left-color:#777'><div class='hd'><b>Cash</b>"
          f"<span class='sig' style='background:#777'>{pl['cash_pct']:g}% · ₹{pl['cash']:,} rakho</span></div></div>")
    if pl["notes"]:
        h += "<ul class='note'>" + "".join(f"<li>{E(n)}</li>" for n in pl["notes"]) + "</ul>"
    if pl.get("alternative"):
        h += "<h3>Zyada risk wala option</h3>" + "".join(_pos_card(x, cfg) for x in pl["alternative"])
    return h


def _stats_table(stats: dict) -> str:
    rows = [("Trades", "trades"), ("Win rate %", "win_rate"), ("Avg profit per trade (R)", "avg_r"),
            ("Total profit (R)", "total_r"), ("Profit factor", "profit_factor"),
            ("Worst drawdown (R)", "max_drawdown_r"), ("Avg win (R)", "avg_win_r"), ("Avg loss (R)", "avg_loss_r"),
            ("Median hold of winners (days)", "median_hold_days_winners"),
            ("Median hold of winners (minutes)", "median_hold_minutes_winners"),
            ("Target hit %", "pct_target"), ("Stop-loss hit %", "pct_sl"), ("Time exit %", "pct_time")]
    head = "".join(f"<th>{E(k)}</th>" for k in stats)
    body = "".join(f"<tr><td class='l'>{E(lbl)}</td>" + "".join(f"<td>{E(stats[k].get(key, '-'))}</td>" for k in stats)
                   + "</tr>" for lbl, key in rows)
    return f"<table><tr><th></th>{head}</tr>{body}</table>"


def write_report(decisions, stats, model, cfg, errors, out, has_charts, journal_html="", market_line="", plan_block=""):
    low, mid, high = cfg.tfs
    N = cfg.tf_names
    decisions = sorted(decisions, key=lambda d: (SIG_ORDER[d["signal"]],
                                                  -((d["plan"] or {}).get("expectancy_r") or -9)))
    cards, quiet = [], []
    for d in decisions:
        p = d["plan"]
        if d["signal"] == "NO TRADE":
            tr = d["trends"]
            link = f'<a href="charts/{E(d["ticker"])}.html">chart</a>' if has_charts else ""
            f = d.get("fund")
            fg = f"<b style='color:{GRADE_COLOR[f.grade]}'>{E(f.summary())}</b>" if f else "-"
            quiet.append(f"<tr><td class='l'>{E(d['ticker'])}</td><td>₹{d['price']:,.2f}</td><td class='l'>{fg}</td>"
                         f"<td>{E(tr[high])}</td><td>{E(tr[mid])}</td><td>{E(tr[low])}</td><td>{link}</td></tr>")
            continue
        col = SIG_COLOR[d["signal"]]
        chart = f' · <a href="charts/{E(d["ticker"])}.html">chart</a>' if has_charts else ""
        tr = d["trends"]
        head = (f"<div class='hd'><b>{E(d['ticker'])}</b> <span class='px'>₹{d['price']:,.2f}</span>"
                f"<span class='tr'>Trend — {N[high]}: {E(tr[high])} · {N[mid]}: {E(tr[mid])} · {N[low]}: {E(tr[low])}{chart}</span></div>")
        body = (f"<p class='small'>Data: {E(' · '.join(d.get('data_notes') or []))}</p>" if d.get("data_notes") else "")
        body += _fund_block(d.get("fund"))
        body += "<div class='step'><div class='sh'>2. Technical setup (chart)</div>"
        if p:
            prob_src = "AI model" if (cfg.use_ai_probability and p["p_ai"] is not None) else "past similar trades"
            stock_hist = f"{_pct(p['p_stock'])} ({p['n_stock']} trades)" if p["n_stock"] else "data kam"
            grid = [
                ("Setup", f"{p['side']} · {p['entry_tf']} {p['pattern']} zone"),
                ("Entry", f"₹{p['entry']:,.2f}"), ("Stop-loss", f"₹{p['stop_loss']:,.2f}"),
                ("Target", f"₹{p['target']:,.2f}"), ("Reward:Risk", p["rr"]),
                (f"Win probability ({prob_src})", _pct(p["probability"])),
                ("Is stock par sab purane setups ka win rate", stock_hist),
                ("AI ki raay (experimental)", _pct(p["p_ai"])),
                ("Expected profit / trade", f"{p['expectancy_r']:+.2f} R" if p["expectancy_r"] is not None else "-"),
                ("Kitna time hold", _hold(p["hold"], cfg)),
            ]
            body += "<div class='grid'>" + "".join(f"<div><span>{E(k)}</span><b>{E(v)}</b></div>" for k, v in grid) + "</div>"
            rs = "".join(f"<li><span class='{'pos' if pts > 0 else 'neg' if pts < 0 else 'neu'}'>{pts:+g}</span> {E(t)}</li>"
                         for t, pts in p["reasons"])
            body += f"<details><summary>Technical score kaise bana? ({p['score']})</summary><ul>{rs}</ul>"
            body += f"<p class='small'>Target: {E(p['target_from'])}. Zone banna shuru: {E(p['zone_from'])}.</p></details>"
        else:
            body += "<p class='small'>Koi achha zone setup nahi.</p>"
        body += "</div>"
        body += (f"<div class='step final' style='border-color:{col}'><div class='sh'>3. Final decision "
                 f"<span class='sig' style='background:{col}'>{E(d['signal'])}</span>"
                 + (f"<span class='cf'>confidence {E(d['confidence'])}</span>" if d["confidence"] else "")
                 + f"</div><p>{E(d['explain'])}</p></div>")
        cards.append(f"<div class='card' style='border-left-color:{col}'>{head}{body}</div>")

    m = model.metrics if model else {}
    if "auc" in m:
        ai = (f"<p>Model ko purane {m['train_trades']} trades par train kiya, phir naye {m['test_trades']} trades "
              f"({E(m['test_period'])}) par test kiya jo usne kabhi nahi dekhe the:</p><ul>"
              f"<li>Sab trades ka win rate: <b>{m['base_win_rate']}%</b>, avg {m['all_avg_r']:+.3f} R</li>"
              f"<li>Sirf rules pass karne wale: <b>{m['rules_trades']}</b> trades, win rate {E(m['rules_win_rate'])}%, avg {E(m['rules_avg_r'])} R</li>"
              f"<li>Rules + AI filter (prob ≥ {cfg.min_probability:.0%}, expectancy ≥ {cfg.min_expectancy_r:g}R): <b>{m['picked_trades']}</b> trades, "
              f"win rate <b>{E(m['picked_win_rate'])}%</b>, avg {E(m['picked_avg_r'])} R</li>"
              f"<li>AUC {m['auc']} (0.5 = sikka uchhalna, 0.6+ = kaam ka, 0.7+ = bahut achha)</li></ul>")
    else:
        ai = f"<p>{E(m.get('note', 'AI model trained nahi hua.'))}</p>"
    if model and model.weights:
        ai += ("<p>AI ne kya seekha (+ = jeetne ka chance badhata hai, − = ghatata hai):</p><ul>"
               + "".join(f"<li><span class='{'pos' if w['weight'] > 0 else 'neg'}'>{w['weight']:+.2f}</span> {E(w['meaning'])}</li>"
                         for w in model.weights[:8]) + "</ul>")

    errs = "".join(f"<li>{E(e)}</li>" for e in errors)
    page = f"""<!doctype html><html><head><meta charset="utf-8"><title>MTF Zone Signals</title>
<style>
body{{font-family:system-ui,-apple-system,sans-serif;margin:0;background:#f6f7f9;color:#1d1d1f}}
main{{max-width:1050px;margin:auto;padding:24px}} h1{{font-size:24px}} h2{{margin-top:36px;font-size:19px}}
.card{{background:#fff;border-radius:10px;padding:14px 18px;margin:12px 0;border-left:6px solid #777;box-shadow:0 1px 3px #0001}}
.hd{{display:flex;gap:12px;align-items:center;flex-wrap:wrap}} .px{{color:#555}}
.sig{{color:#fff;padding:3px 10px;border-radius:5px;font-weight:700;font-size:13px}}
.cf{{font-size:12px;background:#eef;padding:2px 8px;border-radius:5px}} .tr{{font-size:12px;color:#666;margin-left:auto}}
.grid{{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px;margin:8px 0}}
.grid div{{background:#f6f7f9;border-radius:6px;padding:6px 9px}} .grid span{{display:block;font-size:11px;color:#666}}
.pos{{color:#0a7d32;font-weight:700}} .neg{{color:#c62828;font-weight:700}} .neu{{color:#888}}
.small,.note{{font-size:13px;color:#555}} table{{border-collapse:collapse;background:#fff;font-size:13px}}
td,th{{border:1px solid #e2e2e2;padding:5px 10px;text-align:right}} th{{background:#f0f0f0}} td.l{{text-align:left}}
.step{{border-top:1px dashed #e2e2e2;padding:8px 0 4px}} .sh{{font-weight:700;font-size:14px;display:flex;gap:10px;align-items:center;flex-wrap:wrap}}
.final{{border:2px solid;border-radius:8px;padding:8px 12px;margin-top:8px}} table.ft{{width:100%;margin-top:6px}} table.ft td{{padding:3px 6px}}
.warn{{background:#fff4e5;border:1px solid #f0c27b;padding:10px 14px;border-radius:8px;font-size:13px}}
</style></head><body><main>
<h1>Multi-timeframe zone signals — {E(cfg.profile.upper())} mode</h1>
<p class="note">Data as of {E(decisions[0]["asof"] if decisions else "-")} · timeframes {N[low]} / {N[mid]} / {N[high]}{market_line}</p>
<div class="warn">Ye tool probability batata hai, guarantee nahi. Backtest pichhla data hai, future alag ho sakta hai.
Har trade mein stop-loss lagao, ek trade mein capital ka {cfg.risk_per_trade_pct:g}% se zyada risk mat lo, aur pehle paper trading karo.
Ye financial advice nahi hai.</div>
<p class="note">Capital ₹{cfg.capital:,.0f} · risk/trade {cfg.risk_per_trade_pct:g}% · min R:R {cfg.min_rr:g} ·
min probability {cfg.min_probability:.0%} · {"intraday: same-day square-off, no new entry after " + cfg.no_entry_after if cfg.intraday else f"max hold {cfg.max_hold_bars} trading days"}.
{f"<br>Tuned settings in use (from {E(cfg.tuned_info['date'])}): {E(cfg.tuned_info['params'])}" if cfg.tuned_info else ""}
<b>1R</b> = ek trade mein jitna risk liya (entry − SL). +2R matlab risk ka double kamaya.</p>
{plan_block}
<h2>Sab stocks ka analysis</h2>{''.join(cards) or '<p>Aaj kisi stock mein high-probability setup nahi mila. Ye bhi ek signal hai — wait karo.</p>'}
{f"<h2>No trade ({len(quiet)} stocks)</h2><p class='note'>Abhi koi achha chart setup nahi. STRONG fundamentals wale stocks watchlist mein rakho — achha zone aane par signal aayega.</p><table><tr><th>Stock</th><th>Price</th><th>Fundamentals</th><th>{N[high]}</th><th>{N[mid]}</th><th>{N[low]}</th><th></th></tr>{''.join(quiet)}</table>" if quiet else ""}
<h2>Backtest — ye rules pichhle saalon mein kaise chale (sirf rules-pass trades)</h2>
{_stats_table(stats) if stats else '<p>Backtest nahi chala.</p>'}
{'<p><a href="charts/_equity.html">Equity curve dekho</a></p>' if has_charts and stats else ''}
<h2>AI model (experimental) — kitna bharosa karein?</h2>
<p class='note'>Asli NSE data (2013–2026) par saal-dar-saal test mein AI filter consistent behtar nahi nikla, isliye decision
ab past similar trades ke asli results se hota hai. AI ki raay sirf dikhayi jaati hai.</p>{ai}
{journal_html}
{f'<h2>Skipped</h2><ul>{errs}</ul>' if errors else ''}
</main></body></html>"""
    (out / "report.html").write_text(page, encoding="utf-8")
