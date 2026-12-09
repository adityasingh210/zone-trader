"""All tunable rules in one place. Change values here instead of editing logic.

Two trading PROFILES share the same engine, only the timeframes and a few limits differ:
  swing    : entry on Daily, confirm on Weekly + Monthly, hold days-weeks (delivery)
  intraday : entry on 15-min, confirm on 1-hour + Daily, square-off same day
"""
import json
from dataclasses import dataclass, field, fields
from pathlib import Path

PROFILES = {
    "swing": dict(
        tfs=("D", "W", "M"), tf_names={"D": "Daily", "W": "Weekly", "M": "Monthly"},
        entry_timeframes=("D", "W"), lookback_days={"D": 450, "W": 1500, "M": 3700},
        max_hold_bars=60, cost_pct=0.25, intraday=False, allow_short_trades=False,
        rs_tf="W", rs_bars=13, min_rr=2.0, max_target_rr=4.0, fundamentals_gate=True,
        bar_minutes=None,
        # tested on 105 real NSE stocks 2013-2026 (see README "Real data results")
        max_zone_height_atr=1.0, max_curve=0.66, min_risk_pct=3.0, require_htf_alignment=False,
        dp_charge=14.75,
    ),
    "intraday": dict(
        tfs=("15m", "1h", "1d"), tf_names={"15m": "15-min", "1h": "1-hour", "1d": "Daily"},
        entry_timeframes=("15m", "1h"), lookback_days={"15m": 10, "1h": 60, "1d": 500},
        max_hold_bars=25, cost_pct=0.08, intraday=True, allow_short_trades=True,
        rs_tf="1d", rs_bars=10, min_rr=1.5, max_target_rr=3.0, fundamentals_gate=False,
        bar_minutes=15, dp_charge=0.0,       # intraday: no DP charge (shares never reach demat)
        # NOT tested on real intraday data yet -> experimental
    ),
}

TUNABLE = ("min_rr", "max_target_rr", "sl_buffer_atr", "min_sl_atr")


@dataclass
class Settings:
    profile: str = "swing"

    # ---------------- Money / risk ----------------
    capital: float = 100_000.0          # total trading capital (INR)
    risk_per_trade_pct: float = 1.0     # max loss per trade as % of capital
    max_alloc_pct: float = 20.0         # max capital in a single stock (%)
    cost_pct: float = 0.25              # round-trip % costs (STT, exchange, stamp, GST), % of trade value
    dp_charge: float = 14.75            # fixed ₹ per stock per sell day (Dhan: 12.5 + GST). Kills tiny trades!
    max_positions: int = 5              # allocator: at most this many stocks at once (portfolio backtests used 5)
    near_entry_pct: float = 2.5         # setups within this % of entry are planned first (they actually fill)

    # ---------------- Candle classification ----------------
    atr_period: int = 14
    base_body_ratio: float = 0.50       # base candle: body <= 50% of its range
    base_max_range_atr: float = 1.0     # base candle should not be a huge candle
    leg_body_ratio: float = 0.60        # explosive candle: body >= 60% of range
    leg_min_range_atr: float = 1.10     # explosive candle: range >= 1.1 x ATR
    max_base_candles: int = 4           # more candles at base = weaker zone
    max_zone_height_atr: float = 2.0    # very wide zones give a bad stop-loss
    departure_bars: int = 5             # bars used to judge how strongly price left
    max_touches: int = 2                # zones tested more than this are dead
    only_fresh_zones: bool = True       # trade only zones never re-tested (classic rule)

    # ---------------- Timeframes (filled from the profile) ----------------
    tfs: tuple = ("D", "W", "M")        # (entry/low, mid, high)
    tf_names: dict = field(default_factory=dict)
    entry_timeframes: tuple = ("D", "W")
    lookback_days: dict = field(default_factory=dict)
    intraday: bool = False
    bar_minutes: int = None
    no_entry_after: str = "14:45"       # intraday: no new trades after this time
    allow_short_trades: bool = False    # swing delivery cannot short overnight
    use_ai_size: bool = False           # AI score -> 0.5x/1x/1.5x risk. OFF: no edge in 2016-22 (v12 walk-forward test)
    max_sector_pct: float = 0.0         # >0: max share of capital per sector in today's plan (untested: no sector history)
    trail_atr: float = 0.0              # >0: after partial/breakeven, trail stop k x ATR behind best price

    # ---------------- Trade plan ----------------
    sl_buffer_atr: float = 0.25         # SL = distal line -/+ 0.25 x ATR
    min_sl_atr: float = 1.0             # SL at least 1 x ATR from entry
    min_rr: float = 2.0                 # reject trades with reward:risk below this
    default_rr: float = 3.0             # target when no opposing zone exists
    max_target_rr: float = 4.0          # cap far targets: closer target = higher win probability
    near_pct: float = 5.0               # "NEAR" if price within this % of entry (intraday: 1%)
    max_distance_pct: float = 20.0      # ignore zones further than this from price
    require_htf_alignment: bool = True  # no long if mid-TF trend DOWN, no short if UP
    max_hold_bars: int = 60             # exit after this many entry-TF bars if nothing hit
    be_trigger_r: float = 0.0           # move SL to entry after price moves this many R in favour (0 = off)
    partial_r: float = 0.0              # book part of the position at this many R (0 = off)
    partial_frac: float = 0.5           # ... this fraction
    require_market_ok: bool = False     # no buys when Nifty (mid TF) trend is DOWN
    require_above_ema200: bool = False  # buy only stocks above their 200-day average (long-term uptrend)
    max_curve: float = 1.0              # reject buys in the top part of the range (1.0 = off)
    min_risk_pct: float = 0.0           # reject trades whose SL is closer than this % (costs eat them)

    # ---------------- Market regime ----------------
    index_ticker: str = "^NSEI"         # Nifty 50 - the "market" mood
    rs_tf: str = "W"                    # relative strength measured on this TF
    rs_bars: int = 13                   # ... over this many bars (13 weeks ~ 3 months)

    # ---------------- Decision ----------------
    use_ai_gate: bool = False           # High-win style: AI keeps only its better half of setups
    use_ai_probability: bool = False    # real-data test: AI filter was NOT consistently better -> off
    min_probability: float = 0.25       # historical chance of finishing in profit
    min_expectancy_r: float = 0.15      # expected profit per trade, in R (risk units)
    ml_min_trades: int = 150            # need this many past trades to train the AI model

    # ---------------- Fundamentals ----------------
    use_fundamentals: bool = True
    fundamentals_gate: bool = True      # block BUY on fundamentally WEAK companies

    # ---------------- Data ----------------
    years_of_data: int = 10
    tuned_info: dict = None
    style: str = "profit"

    def __post_init__(self):
        if not self.tf_names:                       # plain Settings() = profile defaults
            for k, v in PROFILES[self.profile].items():
                setattr(self, k, v)


def make_settings(profile: str = "swing", tuned_file="tuned_params.json", use_tuned=True) -> Settings:
    cfg = Settings(profile=profile)
    for k, v in PROFILES[profile].items():
        setattr(cfg, k, v)
    if profile == "intraday":
        cfg.near_pct, cfg.max_distance_pct = 1.0, 4.0
    if use_tuned and Path(tuned_file).exists():
        data = json.loads(Path(tuned_file).read_text()).get(profile)
        if data:
            for k, v in data["params"].items():
                if k in TUNABLE:
                    setattr(cfg, k, v)
            cfg.tuned_info = data
    return cfg


STYLES = {
    # tested on 500 NSE stocks, unseen 2023-26 longs: rules 62% win +0.11R; with AI gate 65% win, +0.195R
    "highwin": dict(partial_r=0.75, partial_frac=0.5, max_target_rr=2.0, min_rr=1.0, min_sl_atr=2.0, use_ai_gate=True,
                    min_expectancy_r=0.05),
    # ~29% wins but bigger winners, avg +0.20R
    "profit": dict(),
}


def apply_style(cfg, style):
    for k, v in STYLES.get(style, {}).items():
        setattr(cfg, k, v)
    cfg.style = style
    return cfg


def tf_name(cfg, tf):
    return cfg.tf_names.get(tf, tf)


assert {f.name for f in fields(Settings)} >= {k for p in PROFILES.values() for k in p}


def load_dotenv(path=".env"):
    """Tiny .env reader (KEY=VALUE lines) so Telegram/Email/Dhan keys stay out of the code. Real env vars win."""
    import os
    from pathlib import Path

    p = Path(path)
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.split("=", 1)
                if k.strip() and v.strip() and not os.environ.get(k.strip()):
                    os.environ[k.strip()] = v.strip().strip('"').strip("'")
