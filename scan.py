"""Command-line version. For the clickable app run:  streamlit run app.py

  python scan.py --watchlist watchlist.txt --capital 2000            # swing / delivery
  python scan.py --watchlist watchlist.txt --style profit            # ~29% wins, bigger winners
  python scan.py --watchlist watchlist.txt --mode intraday           # intraday (experimental)
  python scan.py --watchlist watchlist.txt --tune                    # weekly self-tuning
  python scan.py --watchlist watchlist.txt --capital 10000 --notify   # + Telegram digest (--dry-run = sirf print)
"""
import argparse
import sys
from pathlib import Path

import pandas as pd

from mtfscan import journal
from mtfscan.chart import equity_chart, make_chart
from mtfscan.config import load_dotenv
from mtfscan.pipeline import run
from mtfscan.report import plan_html, write_report


def parse():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--mode", choices=["swing", "intraday"], default="swing")
    p.add_argument("--style", choices=["highwin", "profit"], default="highwin",
                   help="highwin = ~6 in 10 trades profitable (AI filter, half booked at 0.75R); profit = ~3 in 10 but bigger winners")
    p.add_argument("--tickers", nargs="*", default=[])
    p.add_argument("--watchlist", help="text file, one symbol per line")
    p.add_argument("--capital", type=float)
    p.add_argument("--risk", type=float, help="risk per trade, %% of capital")
    p.add_argument("--min-rr", type=float)
    p.add_argument("--min-prob", type=float)
    p.add_argument("--csv-dir", help="load <SYMBOL>.csv files instead of downloading")
    p.add_argument("--refresh", action="store_true")
    p.add_argument("--out", default="output")
    p.add_argument("--no-charts", action="store_true")
    p.add_argument("--no-fundamentals", action="store_true")
    p.add_argument("--fundamentals-csv")
    p.add_argument("--no-index", action="store_true")
    p.add_argument("--tune", action="store_true")
    p.add_argument("--ignore-tuned", action="store_true")
    p.add_argument("--journal-dir", default="journal")
    p.add_argument("--source", choices=["auto", "yahoo", "nse", "dhan"], default="auto")
    p.add_argument("--mom-share", type=float, default=0.5, help="fraction of capital in monthly momentum (0-1)")
    p.add_argument("--gold-share", type=float, default=0.0, help="fraction of capital held in GOLDBEES (0-1), rebalanced every January")
    p.add_argument("--notify", action="store_true", help="send the daily digest to Telegram (env TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID)")
    p.add_argument("--dry-run", action="store_true", help="with --notify: print the digest instead of sending")
    return p.parse_args()


def main():
    load_dotenv()
    a = parse()
    try:
        res = run(a)
    except (ValueError, RuntimeError) as e:
        sys.exit(str(e))
    cfg, out = res["cfg"], Path(a.out)
    (out / "charts").mkdir(parents=True, exist_ok=True)
    trades, decisions, pl = res["trades"], res["decisions"], res["plan"]
    if not trades.empty:
        trades.to_csv(out / "backtest_trades.csv", index=False)

    print("\nSignals:")
    rows = []
    for m, dec in zip(res["markets"], decisions):
        p = dec["plan"]
        f = res["funds"].get(m.ticker)
        fg = f.grade if f else "-"
        if dec["signal"] != "NO TRADE":
            line = f"  {m.ticker:<15} fund {fg:<8} {dec['signal']:<26}"
            if p:
                h = p["hold"]
                line += (f" entry {p['entry']:>10,.2f}  SL {p['stop_loss']:>10,.2f}  T {p['target']:>10,.2f}"
                         f"  RR {p['rr']:<5} hold {('~%s %s' % (h['median'], h['unit'])) if h else '-'}")
            print(line)
        for x in dec["all_plans"]:
            rows.append({k: v for k, v in x.items() if k not in ("zone", "features", "reasons", "hold")}
                        | {"signal_for_stock": dec["signal"], "fundamentals": fg})
        if not a.no_charts:
            make_chart(m, dec, out / "charts" / f"{m.ticker}.html")
    pd.DataFrame(rows).to_csv(out / "all_setups_today.csv", index=False)
    if not a.no_charts and not trades.empty:
        equity_chart(trades, out / "charts" / "_equity.html")

    mo, bo, rb = res.get("momentum"), res.get("breakouts"), res.get("rebalance")
    if mo is not None and len(mo):
        print(f"\n=== Momentum (monthly) — {'REBALANCE KARO' if rb and rb['rebalance_now'] else 'agla rebalance ' + str(rb['month_end'].date()) if rb else ''} ===")
        print(mo[["rank", "ticker", "price", "momentum_pct", "shares", "amount"]].to_string(index=False))
    if bo is not None and len(bo):
        print("\n=== Aaj ke breakouts (kal open par BUY, SL niche, exit: close < EMA20) ===")
        print(bo.to_string(index=False))
    print(f"\n=== Zones plan (₹{pl['capital']:,.0f}) — market {res['state']} ===")
    for x in pl["positions"] or (pl["alternative"] or []):
        print(f"\n  {'' if pl['positions'] else '[zyada risk option] '}{x['ticker']}  {x['pct']}% · ₹{x['amount']:,} · {x['shares']} shares")
        for i, st in enumerate(x["steps"], 1):
            print(f"    {i}. {st}")
    print(f"\n  Cash: {pl['cash_pct']}% · ₹{pl['cash']:,}")
    for n in pl["notes"]:
        print("  - " + n)
    pd.DataFrame([{k: v for k, v in x.items() if k not in ("reasons", "fund", "hold", "explain", "steps")}
                  for x in pl["positions"]]).to_csv(out / "plan.csv", index=False)
    write_report(decisions, res["stats"], res["model"], cfg, res["errors"], out, not a.no_charts,
                 journal_html=journal.summary_html(res["journal"]), market_line=res["market_line"],
                 plan_block=plan_html(pl, cfg))
    for side, s in res["stats"].items():
        print(f"\nBacktest {side}: {s['trades']} trades, win {s['win_rate']}%, avg {s['avg_r']:+.3f}R, "
              f"PF {s['profit_factor']}, max DD {s['max_drawdown_r']}R")
    print(f"\nOpen {out / 'report.html'}   (ya app: streamlit run app.py)")
    if a.notify:
        from mtfscan import notify

        try:
            text = notify.digest(res)
        except Exception as e:                     # a formatting bug must never cost you the day's alert
            pl = res["plan"]
            text = "Zone Trader — digest format error (" + type(e).__name__ + "), short version:\n" + "\n".join(
                f"{x['ticker']} {x['signal']} entry {x['entry']} SL {x['stop_loss']} T {x['target']} qty {x['shares']}"
                for x in pl["positions"]) + ("" if pl["positions"] else "Aaj koi zone trade nahi.")
        for ch, st in notify.send_all(text, dry_run=a.dry_run).items():
            print(f"{ch}: {st}")


if __name__ == "__main__":
    main()
