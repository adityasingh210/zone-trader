"""Self-tuning with an overfitting guard (walk-forward).

Tries combinations of the trade-plan settings on the OLDER 70% of history,
picks the best, then checks it on the NEWER 30% it never saw.
New settings are saved ONLY if they also beat the current defaults on that
unseen part and make money there. Otherwise the defaults stay.

Run with:  python scan.py --watchlist watchlist.txt --tune
Saved to tuned_params.json and used automatically by later runs.
"""
import datetime as dt
import itertools
import json
from pathlib import Path

import pandas as pd

from .backtest import backtest_market

GRID = {
    "max_target_rr": [2.5, 3.0, 4.0, 5.0],
    "sl_buffer_atr": [0.1, 0.25, 0.5],
    "min_sl_atr": [0.75, 1.0, 1.5],
}
MIN_RR = [1.5, 2.0, 2.5, 3.0]


def _run(markets, cfg, params):
    for k, v in params.items():
        setattr(cfg, k, v)
    t = pd.DataFrame([tr for m in markets for tr in backtest_market(m)])
    return t


def _score(t, cut, min_rr, side_ok):
    if t.empty:
        return (None, 0), (None, 0)
    sel = t[t["passes_rules"] & (t["rr"] >= min_rr) & t["side"].isin(side_ok)]
    tr, va = sel[sel["date"] < cut], sel[sel["date"] >= cut]
    f = lambda x: (round(float(x["r"].mean()), 4) if len(x) else None, int(len(x)))
    return f(tr), f(va)


def tune(markets, cfg, out_file="tuned_params.json", log=print) -> dict:
    side_ok = ["LONG", "SHORT"] if cfg.allow_short_trades else ["LONG"]
    base = {k: getattr(cfg, k) for k in list(GRID) + ["min_rr"]}
    cfg.min_rr = 0.0                                     # rr filter applied afterwards (cheap)

    t0 = _run(markets, cfg, {k: base[k] for k in GRID})
    if t0.empty:
        return {"accepted": False, "note": "no trades"}
    cut = t0["date"].quantile(0.7)
    (d_tr, d_ntr), (d_va, d_nva) = _score(t0, cut, base["min_rr"], side_ok)
    log(f"  default: train {d_tr}R ({d_ntr} trades) | unseen {d_va}R ({d_nva} trades)")
    min_n = max(30, int(0.2 * d_ntr))

    results = []
    combos = list(itertools.product(*GRID.values()))
    for n, vals in enumerate(combos, 1):
        params = dict(zip(GRID, vals))
        t = _run(markets, cfg, params)
        for mr in MIN_RR:
            (tr, ntr), (va, nva) = _score(t, cut, mr, side_ok)
            if tr is not None and ntr >= min_n:
                results.append({**params, "min_rr": mr, "train_r": tr, "train_n": ntr, "val_r": va, "val_n": nva})
        if n % 6 == 0:
            log(f"  tried {n}/{len(combos)} combinations...")

    for k, v in base.items():                            # restore
        setattr(cfg, k, v)
    if not results:
        return {"accepted": False, "note": "not enough trades to tune"}

    res = pd.DataFrame(results).sort_values("train_r", ascending=False)
    best = res.iloc[0].to_dict()
    ok = (best["val_r"] is not None and best["val_n"] >= 20 and best["val_r"] > 0 and best["train_r"] > 0
          and (d_va is None or best["val_r"] > d_va))      # must make money on BOTH old and unseen data
    params = {k: (float(best[k])) for k in list(GRID) + ["min_rr"]}
    info = {"accepted": bool(ok), "params": params, "train_r": best["train_r"], "train_n": int(best["train_n"]),
            "val_r": best["val_r"], "val_n": int(best["val_n"]), "default_val_r": d_va,
            "date": str(dt.date.today()), "tested": int(len(res))}
    if ok:
        p = Path(out_file)
        data = json.loads(p.read_text()) if p.exists() else {}
        data[cfg.profile] = info
        p.write_text(json.dumps(data, indent=2))
        for k, v in params.items():
            setattr(cfg, k, v)
        cfg.tuned_info = info
    return info
