"""The "AI" part: learn from past trades which setups tend to win.

Model: logistic regression (simple, stable, and explainable - every feature
gets a weight you can read). Input = the setup's features, output = probability
that the trade ends in profit.

Honesty checks built in:
 * walk-forward test: trained on the OLDER 70% of trades, scored on the NEWER 30%
   it has never seen -> those numbers are what you can roughly expect live.
 * if there are too few trades, no model is trained and historical win rates are used.
"""
import numpy as np
import pandas as pd

from .setups import FEATURES

PLAIN = {
    "direction": "Long (buy) setup hona",
    "entry_tf_mid": "Bade (mid) timeframe ke zone se entry",
    "reversal_pattern": "Reversal pattern (DBR/RBD)",
    "base_count": "Base mein zyada candles",
    "legout_atr": "Zone se nikalne wali candle ki taakat",
    "departure": "Price zone se kitna door bhaga",
    "height_atr": "Zone ki motai (chaudai)",
    "vol_ratio": "Zone volume ke saath bana",
    "dlv_ratio": "Zone banne wale din delivery % zyada (bade investors)",
    "rr": "Reward:Risk zyada",
    "conf_mid": "Mid timeframe zone ke saath confluence",
    "conf_high": "High timeframe zone ke saath confluence",
    "mid_align": "Mid timeframe trend trade ki direction mein",
    "high_align": "High timeframe trend trade ki direction mein",
    "low_align": "Entry timeframe trend trade ki direction mein",
    "mkt_align": "Nifty (market) ka trend trade ki direction mein",
    "rs": "Stock Nifty se zyada strong (trade direction mein)",
    "rs_known": "Relative strength data available",
    "curve": "Price range mein galat side par (mehenga buy / sasta sell)",
    "curve_known": "Range clear hona",
    "dist_atr": "Price zone se door hona",
    "atr_pct": "Stock zyada volatile hona",
    "zone_age_days": "Zone purana hona",
    "zone_quality": "Zone quality score",
    "minutes_from_open": "Din mein der se entry (intraday)",
    "above_ema200": "Stock 200-EMA ke sahi side (lambi trend saath)",
    "ema200_dist": "200-EMA se door (trade direction mein)",
}


def _gbm():
    from sklearn.ensemble import HistGradientBoostingClassifier

    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                          min_samples_leaf=80, l2_regularization=1.0,
                                          random_state=0)   # fixed seed: same data -> same AI picks every run


class WinModel:
    """use_ai_gate=False: experimental logistic model (opinion only).
    use_ai_gate=True : gradient-boosting ranker that FILTERS trades (keeps its better half).
        Tested on 500 NSE stocks: beat rules in 6 of 7 years (2016-22) and on unseen 2023-26
        (win 61% -> 63%, avg +0.11R -> +0.18R). Stats shown to you come from year-by-year
        walk-forward predictions (each year predicted by a model trained only on earlier years)."""

    def __init__(self):
        self.pipe, self.metrics, self.weights = None, {}, []
        self.gbm, self.threshold, self.picked_oos = None, None, None
        self.size_cuts = {}

    def fit(self, trades: pd.DataFrame, cfg):
        if getattr(cfg, "use_ai_gate", False):
            self._fit_gate(trades, cfg)
        return self._fit_logit(trades, cfg)

    def _fit_gate(self, trades, cfg):
        df = trades.copy()
        if len(df) < max(cfg.ml_min_trades, 1000) or df["win"].nunique() < 2:
            self.metrics["gate_note"] = f"AI filter ke liye {len(df)} trades kam hain (1000+ chahiye) - sirf rules"
            return
        df["year"] = pd.to_datetime(df["date"]).dt.year
        years = sorted(df["year"].unique())
        X = lambda d: d[FEATURES].astype(float)
        df["p_oos"], df["pick_oos"], df["size_oos"] = np.nan, False, 1.0
        sides = df["direction"].isin([1, -1] if getattr(cfg, "allow_short_trades", False) else [1])
        rows = []
        for y in years[3:]:
            # purge: train only on trades whose RESULT was known before year y started
            tr = df[pd.to_datetime(df["exit_date"]) < pd.Timestamp(year=int(y), month=1, day=1)]
            te = df[df["year"] == y]
            if len(tr) < 1000 or tr["win"].nunique() < 2 or te.empty:
                continue
            m = _gbm().fit(X(tr), tr["win"])
            th = self._side_thresholds(m, tr)
            p = m.predict_proba(X(te))[:, 1]
            df.loc[te.index, "p_oos"] = p
            df.loc[te.index, "pick_oos"] = p >= te["direction"].map(th).fillna(0.5).to_numpy()
            cuts = self._size_cuts(m, tr, th)          # same rule as live: cut-points from THIS fold's model
            dirs = te["direction"].to_numpy()
            c1 = np.array([cuts.get(d, (-1, 2))[0] for d in dirs]); c2 = np.array([cuts.get(d, (-1, 2))[1] for d in dirs])
            df.loc[te.index, "size_oos"] = np.where(p < c1, 0.5, np.where(p >= c2, 1.5, 1.0))
            R = df.loc[te.index][df.loc[te.index, "passes_rules"] & sides.loc[te.index]]
            P = R[R["pick_oos"]]
            rows.append({"year": int(y), "rules_n": len(R), "rules_win": R["win"].mean() * 100, "rules_r": R["r"].mean(),
                         "ai_n": len(P), "ai_win": P["win"].mean() * 100 if len(P) else np.nan,
                         "ai_r": P["r"].mean() if len(P) else np.nan})
        self.picked_oos = df[df["passes_rules"] & df["pick_oos"] & sides]
        self.gbm = _gbm().fit(X(df), df["win"])
        self.threshold = self._side_thresholds(self.gbm, df)
        # size multiplier: thirds of the AI score among setups the gate would take
        self.size_cuts = self._size_cuts(self.gbm, df, self.threshold)
        if rows:
            yr = pd.DataFrame(rows)
            P = self.picked_oos
            self.metrics.update({
                "gate_years": yr.round(3).to_dict("records"),
                "gate_beats_years": int((yr["ai_r"] > yr["rules_r"]).sum()), "gate_n_years": int(len(yr)),
                "gate_win": round(float(P["win"].mean() * 100), 1) if len(P) else None,
                "gate_avg_r": round(float(P["r"].mean()), 3) if len(P) else None,
                "gate_trades": int(len(P)),
            })

    @staticmethod
    def _size_cuts(m, tr, th):
        """1/3 and 2/3 points of the model's score among rule-passing setups above the gate threshold."""
        cuts = {}
        for d in (1, -1):
            rp = tr[tr["passes_rules"] & (tr["direction"] == d)]
            if len(rp) >= 90:
                p = m.predict_proba(rp[FEATURES].astype(float))[:, 1]
                p = p[p >= th.get(d, 0.5)]
                if len(p) >= 30:
                    cuts[d] = (float(np.quantile(p, 1 / 3)), float(np.quantile(p, 2 / 3)))
        return cuts

    @staticmethod
    def _side_thresholds(m, tr):
        """Median AI score of rule-passing trades, separately for longs and shorts.
        (One shared threshold let weak longs through, because shorts score lower overall.)"""
        th = {}
        for d in (1, -1):
            rp = tr[tr["passes_rules"] & (tr["direction"] == d)]
            th[d] = float(np.median(m.predict_proba(rp[FEATURES].astype(float))[:, 1])) if len(rp) else 0.5
        return th

    def gate_ok(self, feats):
        if self.gbm is None:
            return True
        x = pd.DataFrame([[float(feats[f]) for f in FEATURES]], columns=FEATURES)
        th = self.threshold.get(int(feats["direction"]), 0.5) if isinstance(self.threshold, dict) else self.threshold
        return float(self.gbm.predict_proba(x)[0, 1]) >= th

    def size_mult(self, feats):
        """0.5x / 1x / 1.5x of normal risk, by where this setup's AI score sits among past picks."""
        cuts = self.size_cuts.get(int(feats["direction"])) if self.gbm is not None else None
        if not cuts:
            return 1.0
        p = self.gate_prob(feats)
        return 0.5 if p < cuts[0] else 1.5 if p >= cuts[1] else 1.0

    def gate_prob(self, feats):
        if self.gbm is None:
            return None
        x = pd.DataFrame([[float(feats[f]) for f in FEATURES]], columns=FEATURES)
        return float(self.gbm.predict_proba(x)[0, 1])

    def _fit_logit(self, trades: pd.DataFrame, cfg):
        min_trades = cfg.ml_min_trades
        from sklearn.linear_model import LogisticRegression
        from sklearn.metrics import brier_score_loss, roc_auc_score
        from sklearn.impute import SimpleImputer
        from sklearn.pipeline import make_pipeline
        from sklearn.preprocessing import StandardScaler

        df = trades.sort_values("date").reset_index(drop=True)
        if len(df) < min_trades or df["win"].nunique() < 2:
            self.metrics["note"] = f"only {len(df)} past trades (need {min_trades}) - using historical win rates"
            return self

        X, y = df[FEATURES].astype(float).to_numpy(), df["win"].to_numpy()
        cut = int(len(df) * 0.7)
        make = lambda: make_pipeline(SimpleImputer(strategy="median"), StandardScaler(),
                                     LogisticRegression(C=0.3, max_iter=2000))
        # purge: train only on trades that had EXITED before the first test trade was entered
        tr_mask = (pd.to_datetime(df["exit_date"]) < pd.to_datetime(df["date"].iloc[cut])).to_numpy().copy()
        tr_mask[cut:] = False
        if 0 < y[tr_mask].sum() < tr_mask.sum() and 0 < y[cut:].sum() < len(y) - cut:
            m = make().fit(X[tr_mask], y[tr_mask])
            p = m.predict_proba(X[cut:])[:, 1]
            test = df.iloc[cut:].assign(p=p)
            risk = (test["fill"] - test["stop_loss"]).abs().clip(lower=1e-9)
            cost_r = cfg.cost_pct / 100 * test["fill"] / risk
            test = test.assign(exp=p * (test["rr"] - cost_r) - (1 - p) * (1 + cost_r))
            rules = test[test["passes_rules"]]
            picked = rules[(rules["p"] >= cfg.min_probability) & (rules["exp"] >= cfg.min_expectancy_r)]
            self.metrics.update({
                "train_trades": int(tr_mask.sum()), "test_trades": len(test),
                "test_period": f"{test['date'].min().date()} to {test['date'].max().date()}",
                "auc": round(float(roc_auc_score(y[cut:], p)), 3),
                "brier": round(float(brier_score_loss(y[cut:], p)), 3),
                "base_win_rate": round(float(y[cut:].mean() * 100), 1),
                "picked_trades": int(len(picked)),
                "picked_win_rate": round(float(picked["win"].mean() * 100), 1) if len(picked) else None,
                "all_avg_r": round(float(test["r"].mean()), 3),
                "rules_trades": int(len(rules)),
                "rules_win_rate": round(float(rules["win"].mean() * 100), 1) if len(rules) else None,
                "rules_avg_r": round(float(rules["r"].mean()), 3) if len(rules) else None,
                "picked_avg_r": round(float(picked["r"].mean()), 3) if len(picked) else None,
            })
        self.pipe = make().fit(X, y)                      # final model uses every trade
        coefs = self.pipe[-1].coef_[0]
        self.weights = sorted(
            ({"feature": f, "meaning": PLAIN.get(f, f), "weight": round(float(w), 3)} for f, w in zip(FEATURES, coefs)),
            key=lambda d: -abs(d["weight"]),
        )
        return self

    def predict(self, feats: dict):
        if self.pipe is None:
            return None
        x = np.array([[float(feats[f]) for f in FEATURES]])
        return float(self.pipe.predict_proba(x)[0, 1])


def historical_rate(trades: pd.DataFrame, side: str, ticker: str = None, rr: float = None):
    """Smoothed win rate of past rule-passing trades: (wins+1)/(n+2).
    With rr given, only past trades with a similar reward:risk (+-0.5) are used,
    because a far target is hit less often than a near one."""
    if trades.empty:
        return None, 0
    t = trades[(trades["side"] == side) & trades["passes_rules"]]
    if ticker is not None:
        t = t[t["ticker"] == ticker]
    if rr is not None:
        near = t[(t["rr"] - rr).abs() <= 0.5]
        t = near if len(near) >= 30 else t
    n = len(t)
    return ((t["win"].sum() + 1) / (n + 2) if n else None), n


def historical_avg_r(trades: pd.DataFrame, side: str, rr: float = None):
    """Average R of past rule-passing trades with a similar reward:risk (what you'd have earned per trade)."""
    if trades.empty:
        return None, 0
    t = trades[(trades["side"] == side) & trades["passes_rules"]]
    if rr is not None:
        near = t[(t["rr"] - rr).abs() <= 0.5]
        t = near if len(near) >= 30 else t
    return (float(t["r"].mean()) if len(t) else None), len(t)
