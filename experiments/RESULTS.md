# Side-test results (2026-12-09) - nothing here is in app.py / scan.py

Command: `python experiments/side_test.py --daily-dir <daily csv> --intra-dir <15m csv> --watchlist watchlist_105.txt`
Capital Rs 50,000. Swing: 0.25% charges + 0.05% slippage each side + Rs 14.75 DP per sell, 5 slots, 1% risk.
Intraday: Rs 40 per round trip + 0.05% turnover, exit by 3:15 PM, max 3 trades/day. Intraday data exists only for 2017-2020.

| Strategy | Period | Trades | Win % | CAGR % | Net P&L (Rs) | Sharpe | Max DD % | Charges (Rs) |
|---|---|---|---|---|---|---|---|---|
| RSI-2 | 2016-22 | 1,823 | 50 | -24 | -42,900 | -2.1 | -86 | 45,900 |
| RSI-2 | 2023-26 | 1,023 | 56 | -17 | -25,600 | -1.5 | -53 | 31,200 |
| IBS < 0.20 | 2016-22 | 2,138 | 41 | -54 | -49,800 | -4.1 | -100 | 47,500 |
| IBS < 0.20 | 2023-26 | 1,367 | 53 | -22 | -31,000 | -1.8 | -65 | 42,700 |
| 20-EMA pullback | 2016-22 | 1,545 | 18 | -17 | -36,000 | -1.2 | -73 | 43,400 |
| 20-EMA pullback | 2023-26 | 923 | 16 | -24 | -32,800 | -2.0 | -68 | 29,000 |
| ORB + VWAP + vol | 2017-19 | 2,151 | 37 | wiped out | -118,400 | - | >-100 | 119,700 |
| ORB + VWAP + vol | 2020 | 742 | 38 | wiped out | -55,600 | - | >-100 | 40,600 |
| VWAP pullback | 2017-19 | 2,176 | 27 | wiped out | -144,700 | - | >-100 | 122,500 |
| VWAP pullback | 2020 | 736 | 30 | -94 | -46,800 | -6.3 | -94 | 41,400 |
| PDH/PDL gap | 2017-19 | 551 | 34 | -30 | -32,800 | -3.6 | -68 | 30,900 |
| PDH/PDL gap | 2020 | 336 | 35 | -42 | -20,800 | -3.9 | -42 | 18,500 |
| Supply-zone SHORT 15m | 2017-19 | 2,164 | 33 | wiped out | -61,800 | - | >-100 | 121,700 |
| Supply-zone SHORT 15m | 2020 | 734 | 34 | -18 | -9,200 | -1.1 | -31 | 41,200 |

Per-trade check (before portfolio): RSI-2 gross +0.28%, IBS +0.09/+0.19%, 20-EMA +0.31/+0.07% per trade -
smaller than the ~0.4-0.5% round-trip cost (0.25% + slippage + DP on a ~Rs 10k position). Intraday setups are
already negative BEFORE charges (avg R -0.01 to -0.10). Verdict: none goes into the main system.

## Zones limit-order fill rate by distance (fills within 10 trading days, 105 list, 2016-26)
| Distance from entry | Samples | Fill rate |
|---|---|---|
| 0-1% | 388 | 86% |
| 1-2.5% | 2,639 | 69% |
| 2.5-4% | 4,068 | 48% |
| 4-7% | 10,610 | 26% |
| 7-10% | 12,590 | 12% |
| 10-20% | 47,204 | 3% |
Supports the near-entry (<= 2.5%) ranking now in allocator.plan.

## Zones + AI: watchlist_105 vs watchlist_250 (out-of-sample AI picks, point-in-time liquid, 12 random orderings, Rs 50k, 5 slots)
| List | Period | AI trades/yr | Win % | Avg R | CAGR % | Sharpe | Max DD % |
|---|---|---|---|---|---|---|---|
| 105 | 2016-22 | 89 | 65.0 | 0.142 | 6.2 | 0.68 | -15.8 |
| 105 | 2023-26 | 65 | 68.1 | 0.208 | 0.0 | 0.03 | -16.3 |
| 250 | 2016-22 | 190 | 62.9 | 0.107 | 5.0 | 0.49 | -18.5 |
| 250 | 2023-26 | 214 | 67.3 | 0.226 | 9.6 | 0.86 | -18.8 |
Quality per trade is about the same; 250 gives ~2-3x more setups, so slots stay busy. Mixed: better in 2023-26,
slightly worse in 2016-22. The 250 list is chosen by TODAY's turnover (mild survivorship bias).
