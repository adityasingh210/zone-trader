"""Rupee simulation: what would YOUR capital have done, month by month?

Replays past rule-passing trades in date order with real-world limits:
  * only `max_positions` stocks at a time, only the cash you actually have
  * size = min(risk rule, equal share of capital), whole shares only
  * % costs (STT, stamp, exchange, GST) + fixed DP charge per sell (twice in safe mode)
  * profits are reinvested (sizing uses current equity)
When several setups fill on the same day, the one with the higher rule score is taken first.
"""
import math

import numpy as np
import pandas as pd


def simulate_portfolio(trades: pd.DataFrame, capital: float, risk_pct: float, max_positions: int,
                       cost_pct: float, dp_charge: float, sells_per_trade: int = 1, side="LONG",
                       start=None, end=None):
    t = trades[(trades["side"] == side) & trades["passes_rules"]].copy()
    if start is not None:
        t = t[t["date"] >= pd.Timestamp(start)]
    if end is not None:
        t = t[t["date"] < pd.Timestamp(end)]
    t = t.sort_values(["date", "score"], ascending=[True, False])
    cash, equity = capital, capital
    open_pos = []                       # (exit_date, cash_back, pnl, row)
    done = []
    for _, r in t.iterrows():
        # close positions that exited before this trade's entry day
        still = []
        for p in open_pos:
            if p[0] < r["date"]:
                cash += p[1]
                equity += p[2]
                done.append(p[3])
            else:
                still.append(p)
        open_pos = still
        if len(open_pos) >= max_positions:
            continue
        risk_ps = abs(r["fill"] - r["stop_loss"])
        if risk_ps <= 0:
            continue
        q = min(math.floor(equity * risk_pct / 100 / risk_ps),
                math.floor(min(cash, equity / max_positions) / r["fill"]))
        if q < 1:
            continue
        cost = cost_pct / 100 * r["fill"] * q + dp_charge * sells_per_trade
        d = 1 if side == "LONG" else -1
        pnl = d * (r["exit"] - r["fill"]) * q - cost
        cash -= q * r["fill"]
        rec = {"ticker": r["ticker"], "date": r["date"], "exit_date": r["exit_date"], "shares": q,
               "invested": round(q * r["fill"]), "pnl": round(pnl, 2), "outcome": r["outcome"]}
        open_pos.append((r["exit_date"], q * r["fill"] + pnl, pnl, rec))
    for p in open_pos:
        equity += p[2]
        done.append(p[3])
    return _stats(pd.DataFrame(done), capital)


def _stats(df: pd.DataFrame, capital: float) -> dict:
    if df.empty:
        return {"trades": 0, "final": capital}
    df = df.sort_values("exit_date")
    df["equity"] = capital + df["pnl"].cumsum()
    peak = df["equity"].cummax()
    dd = ((df["equity"] - peak) / peak * 100).min()
    months = pd.period_range(df["date"].min(), df["exit_date"].max(), freq="M")
    monthly = df.groupby(df["exit_date"].dt.to_period("M"))["pnl"].sum().reindex(months, fill_value=0.0)
    years = max((df["exit_date"].max() - df["date"].min()).days / 365.25, 0.5)
    final = float(df["equity"].iloc[-1])
    return {
        "trades": int(len(df)), "win_rate": round(float((df["pnl"] > 0).mean() * 100), 1),
        "final": round(final), "total_pnl": round(final - capital),
        "cagr_pct": round(((final / capital) ** (1 / years) - 1) * 100, 1) if final > 0 else -100.0,
        "avg_month_pnl": round(float(monthly.mean())), "median_month_pnl": round(float(monthly.median())),
        "green_months_pct": round(float((monthly > 0).mean() * 100), 1),
        "worst_month": round(float(monthly.min())), "best_month": round(float(monthly.max())),
        "max_drawdown_pct": round(float(dd), 1), "avg_trade_pnl": round(float(df["pnl"].mean()), 1),
        "monthly": monthly, "trades_df": df,
    }
