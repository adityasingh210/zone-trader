# Side-test v2 (2026-12-09): low-turnover upgrades - nothing here is in app.py / scan.py
Costs: 0.25% round trip + 0.05% slippage per side + Rs 14.75 DP per sell. Rs 50k. Momentum rebalanced monthly;
each number = median over 5 rebalance days (last trading day .. 4 days earlier) x 4 zone orderings.
"Combo" = Rs 25k zones+AI (5 slots) + Rs 25k of the momentum variant (the current system has BASE).
LIQUIDBEES = cash at 6%/yr. GOLDBEES buy&hold: 10.8%/yr 2016-22, 25.1%/yr 2023-26 (2025 alone +72%).

| Universe | Period | Variant | Alone CAGR | Alone DD | Combo CAGR (min..max) | Combo Sharpe | Combo DD |
|---|---|---|---|---|---|---|---|
| PIT top-500 | 2016-22 | BASE (current) | 17.4 | -63.8 | 9.6 (6.4..13.1) | 0.6 | -56.9 |
| PIT top-500 | 2016-22 | DUAL + gold | 17.5 | -46.5 | 9.2 (5.7..13.2) | 0.6 | -53.8 |
| PIT top-500 | 2016-22 | RISKADJ top5 | 24.5 | -47.7 | 14.8 (10.3..17.0) | 0.7 | -44.6 |
| PIT top-500 | 2016-22 | RISKADJ5 + DUAL | 17.9 | -43.7 | 10.3 (7.6..12.6) | 0.6 | -44.2 |
| PIT top-500 | 2023-26 | BASE (current) | 26.7 | -53.6 | 15.6 (12.4..20.3) | 0.8 | -41.2 |
| PIT top-500 | 2023-26 | DUAL + gold | 41.4 | -24.4 | 26.8 (18.3..35.3) | 1.5 | -17.8 |
| PIT top-500 | 2023-26 | RISKADJ top5 | 27.1 | -41.6 | 19.0 (5.7..24.4) | 1.1 | -31.3 |
| PIT top-500 | 2023-26 | RISKADJ5 + DUAL | 42.8 | -24.1 | 29.0 (15.5..35.7) | 1.5 | -19.0 |
| 105 list | 2016-22 | BASE (current) | 32.0 | -39.9 | 20.6 (18.7..23.5) | 1.2 | -31.1 |
| 105 list | 2016-22 | DUAL + gold | 23.9 | -29.9 | 15.2 (13.2..19.7) | 1.0 | -29.4 |
| 105 list | 2016-22 | RISKADJ top5 | 29.5 | -43.3 | 19.2 (17.2..20.2) | 1.2 | -31.6 |
| 105 list | 2016-22 | RISKADJ5 + DUAL | 23.5 | -42.8 | 17.2 (16.0..20.7) | 1.2 | -29.6 |
| 105 list | 2023-26 | BASE (current) | 18.2 | -33.9 | 9.5 (7.3..10.3) | 0.7 | -25.4 |
| 105 list | 2023-26 | DUAL + gold | 30.6 | -23.3 | 12.8 (11.8..14.4) | 0.9 | -21.0 |
| 105 list | 2023-26 | RISKADJ top5 | 12.8 | -34.7 | 3.5 (2.9..10.0) | 0.3 | -25.2 |
| 105 list | 2023-26 | RISKADJ5 + DUAL | 22.4 | -27.0 | 5.0 (2.9..16.6) | 0.4 | -23.0 |

Decomposition: the "12M > 6%" filter alone changes nothing (DUAL+gold = BASE+gold to the decimal). All of DUAL's
effect is the gold switch for money that is not in stocks (empty or unaffordable slots: gold weight 1% in 2023,
12% in 2024, 35% in 2025). Its drawdown cut is consistent (both periods, both universes); its 2023-26 return
jump is mostly the 2025 gold rally, and on the 105 list in 2016-22 it cost ~5%/yr.
RISKADJ top5: better on PIT, worse on 105 in both periods -> not robust.
TREND 55-day breakout: ~0%/yr in every test (PIT 1.5% / 0.6%, 105 -0.4% / 3.7%) -> rejected.
Note: the old "18.4% baseline" was one rebalance-day path; across 5 rebalance days it is 12.4..20.3% (median 15.6%).

## Final test: fixed 20% GOLDBEES, yearly rebalance (0.35% on money moved + DP)
Median of 5 momentum rebalance days x 4 zone orderings (zones-only rows: 12 orderings).
| Universe | Period | Mix | CAGR % | Sharpe | Max DD % | Worst year % |
|---|---|---|---|---|---|---|
| PIT top-500 | 2016-22 | 50/50 as live | 9.7 | 0.58 | -56.9 | -21.9 |
| PIT top-500 | 2016-22 | 40/40/20 gold | 9.4 | 0.68 | -43.0 | -15.7 |
| PIT top-500 | 2023-26 | 50/50 as live | 15.7 | 0.82 | -41.3 | -15.8 |
| PIT top-500 | 2023-26 | 40/40/20 gold | 18.6 | 1.13 | -22.4 | +3.5 |
| 105 list | 2016-22 | 50/50 as live | 20.7 | 1.23 | -31.1 | -9.1 |
| 105 list | 2016-22 | 40/40/20 gold | 16.7 | 1.37 | -22.8 | -4.6 |
| 105 list | 2023-26 | 50/50 as live | 9.5 | 0.68 | -25.5 | -11.8 |
| 105 list | 2023-26 | 40/40/20 gold | 12.7 | 1.06 | -14.8 | -7.3 |
| PIT top-500 | 2016-22 | zones 100% | 2.0 | 0.22 | -29.6 | -12.6 |
| PIT top-500 | 2016-22 | zones 80 / gold 20 | 4.0 | 0.43 | -19.8 | -7.6 |
| PIT top-500 | 2023-26 | zones 100% | 6.2 | 0.56 | -19.6 | -3.3 |
| PIT top-500 | 2023-26 | zones 80 / gold 20 | 10.6 | 1.00 | -11.7 | -1.8 |
| 105 list | 2016-22 | zones 100% | 6.3 | 0.68 | -15.8 | +0.6 |
| 105 list | 2016-22 | zones 80 / gold 20 | 7.3 | 0.92 | -13.8 | +3.8 |
| 105 list | 2023-26 | zones 100% | 0.0 | 0.03 | -16.3 | -4.0 |
| 105 list | 2023-26 | zones 80 / gold 20 | 5.3 | 0.68 | -9.7 | +0.2 |
Sharpe and Max DD improve in all 8 comparisons. CAGR cost in 2016-22: -0.3%/yr (PIT), -4%/yr (105 list, 50/50).
GOLDBEES did 10.8%/yr in 2016-22 (not a boom period), so the drawdown cut is not just the 2025 rally.
