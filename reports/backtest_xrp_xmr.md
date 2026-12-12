# ScalpForge backtest (held-out, real spread)

Generated 2026-12-12 10:34 UTC in 1.1 min by `python -m scalpforge.research`. No orders were placed.

Method: MT5 bid candles with each candle's recorded spread. BUY fills at next open + spread, SELL exits on the ask. Stop first if a candle touches both levels; gaps fill at the open. Max hold 60 candles on M1, 36 on M5. Each history is split by time: variants (stop, reward:risk, spread filter, session) are picked on the older 70% and judged only on the newest 30%. **Stress** reruns the pick with spreads 1.5x wider. **Gross** reruns it with zero spread: the edge before any cost, which no account type can beat. **Default** is one fixed variant (SL 1.5xATR, RR 1.5, no filter, all hours) with no tuning at all.

How to read it: results in R (multiples of the amount risked). **t** is average R over its standard error; 20 combinations were tested, so a few will reach t 2 by luck alone. A **candidate** needs 100+ held-out trades, average R > 0, t >= 2, and a positive average under 1.5x spread.

## Summary

- Tuned picks on held-out data: 3209 trades, **-838.2R** (-0.261R per trade)
- Untuned default on held-out data: 11501 trades, **-5086.3R** (-0.442R per trade)
- Positive in both tuning and test with 30+ test trades: **1 of 20**
- Candidates (pass every bar above): **0** — nothing showed a reliable edge after costs

## By strategy (held-out)

| Strategy | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| ema_pullback | 1132 | -326.2 | -0.288 | 3724 | -1773.5 | -0.476 |
| bb_revert | 311 | -74.5 | -0.240 | 1165 | -417.5 | -0.358 |
| donchian_break | 962 | -263.8 | -0.274 | 2793 | -1242.8 | -0.445 |
| rsi2_trend | 612 | -119.5 | -0.195 | 3616 | -1568.2 | -0.434 |
| london_orb | 192 | -54.2 | -0.282 | 203 | -84.3 | -0.415 |

## By symbol (held-out)

| Symbol | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| XRPUSD | 1007 | -665.6 | -0.661 | 4564 | -2590.6 | -0.568 |
| XMRUSD | 2202 | -172.6 | -0.078 | 6937 | -2495.7 | -0.360 |

## By timeframe (held-out)

| Tf | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| M1 | 976 | -650.6 | -0.667 | 4310 | -2674.9 | -0.621 |
| M5 | 2233 | -187.6 | -0.084 | 7191 | -2411.4 | -0.335 |

## Every combination (sorted by held-out avg R)

| Strategy | Symbol | TF | Picked on tuning | Tune avg R | Test period | Trades | Win % | PF | Total R | Avg R | t | Max DD R | Buy R / Sell R | Stress avg R | Gross avg R (no spread) | Default avg R | Med spread pts | Move % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ema_pullback | XRPUSD | M5 | SL 1.0xATR, RR 1.5, spr<=20%SL, all | 0.25 | 2026-08-31 to 2026-12-12 | 2 | 50 | 1.5 | 0.5 | 0.25 | 0.2 | 1 | -1 / 1.5 | -0.347 | 0.25 | -0.592 | 232 | -42.9 |
| donchian_break | XRPUSD | M5 | SL 2.5xATR, RR 1.5, spr<=10%SL, london_ny | 0.07 | 2026-08-31 to 2026-12-12 | 6 | 50 | 1.28 | 0.8 | 0.139 | 0.27 | 1 | -2 / 2.8 | 0.131 | 0.156 | -0.495 | 232 | -42.9 |
| london_orb | XMRUSD | M5 | SL 1.5xATR, RR 1.0, spr<=10%SL, all | -0.119 | 2026-08-31 to 2026-12-12 | 75 | 54.7 | 1.21 | 7 | 0.093 | 0.81 | 5 | 7 / -0 | 0.04 | 0.173 | 0.059 | 132 | -33.3 |
| bb_revert | XMRUSD | M5 | SL 1.0xATR, RR 1.0, spr<=20%SL, london_ny | 0.162 | 2026-08-31 to 2026-12-12 | 184 | 31 | 1.07 | 8.9 | 0.048 | 0.41 | 20.6 | -17.1 / 26 | -0.018 | 0.11 | -0.02 | 132 | -33.3 |
| ema_pullback | XMRUSD | M1 | SL 1.0xATR, RR 1.5, spr<=10%SL, all | -0.026 | 2026-11-21 to 2026-12-12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 | 0 | -0.619 | 142 | -31.6 |
| bb_revert | XMRUSD | M1 | SL 1.0xATR, RR 1.0, spr<=10%SL, london_ny | 0.156 | 2026-11-21 to 2026-12-12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 | 0 | -0.592 | 142 | -31.6 |
| rsi2_trend | XMRUSD | M1 | SL 1.0xATR, RR 1.0, spr<=10%SL, london_ny | -0.036 | 2026-11-21 to 2026-12-12 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 / 0 | 0 | 0 | -0.569 | 142 | -31.6 |
| donchian_break | XMRUSD | M5 | SL 2.5xATR, RR 2.0, nofilter, all | -0.124 | 2026-08-31 to 2026-12-12 | 590 | 37.3 | 0.89 | -35.1 | -0.06 | -1.2 | 44.9 | -48.2 / 13.1 | -0.087 | 0.003 | -0.118 | 132 | -33.3 |
| rsi2_trend | XMRUSD | M5 | SL 1.0xATR, RR 1.5, spr<=10%SL, london_ny | -0.01 | 2026-08-31 to 2026-12-12 | 495 | 37.4 | 0.9 | -32.5 | -0.066 | -1.21 | 40.5 | -20 / -12.5 | -0.09 | -0.037 | -0.139 | 132 | -33.3 |
| bb_revert | XRPUSD | M5 | SL 1.5xATR, RR 1.0, spr<=20%SL, all | 0.185 | 2026-08-31 to 2026-12-12 | 7 | 42.9 | 0.82 | -0.7 | -0.103 | -0.23 | 3 | -2.6 / 1.9 | -0.128 | 0.188 | -0.417 | 232 | -42.9 |
| ema_pullback | XMRUSD | M5 | SL 1.5xATR, RR 2.0, spr<=10%SL, all | -0.09 | 2026-08-31 to 2026-12-12 | 770 | 30.9 | 0.83 | -90.8 | -0.118 | -2.48 | 107.9 | -70.1 / -20.7 | -0.148 | -0.075 | -0.142 | 132 | -33.3 |
| donchian_break | XMRUSD | M1 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.061 | 2026-11-21 to 2026-12-12 | 72 | 29.2 | 0.71 | -14.1 | -0.196 | -1.34 | 19.2 | -7.3 / -6.9 | -0.325 | -0.086 | -0.605 | 142 | -31.6 |
| london_orb | XRPUSD | M5 | SL 2.5xATR, RR 1.5, nofilter, all | -0.418 | 2026-08-31 to 2026-12-12 | 99 | 23.2 | 0.42 | -43.2 | -0.436 | -4.3 | 46.1 | -17.6 / -25.6 | -0.677 | -0.175 | -0.828 | 232 | -42.9 |
| rsi2_trend | XRPUSD | M5 | SL 1.0xATR, RR 1.5, spr<=20%SL, all | 0.093 | 2026-08-31 to 2026-12-12 | 5 | 20 | 0.37 | -2.5 | -0.5 | -1 | 4 | -4 / 1.5 | -0.592 | 0.25 | -0.516 | 232 | -42.9 |
| ema_pullback | XRPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.68 | 2026-11-21 to 2026-12-12 | 360 | 17.5 | 0.21 | -235.9 | -0.655 | -16.52 | 235.9 | -98 / -137.9 | -0.881 | 0.018 | -0.668 | 232 | -16.3 |
| bb_revert | XRPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.622 | 2026-11-21 to 2026-12-12 | 120 | 13.3 | 0.19 | -82.7 | -0.689 | -9.92 | 84.1 | -34.1 / -48.6 | -0.877 | -0.058 | -0.744 | 232 | -16.3 |
| donchian_break | XRPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.702 | 2026-11-21 to 2026-12-12 | 294 | 13.6 | 0.15 | -215.4 | -0.733 | -18.55 | 215.4 | -123.2 / -92.2 | -0.892 | -0.024 | -0.785 | 232 | -16.3 |
| rsi2_trend | XRPUSD | M1 | SL 1.0xATR, RR 1.5, nofilter, all | -0.623 | 2026-11-21 to 2026-12-12 | 112 | 9.8 | 0.16 | -84.5 | -0.754 | -10.68 | 84.5 | -27.5 / -57 | -1 | -0.069 | -0.693 | 232 | -16.3 |
| london_orb | XRPUSD | M1 | SL 1.5xATR, RR 1.5, nofilter, all | -1 | 2026-11-21 to 2026-12-12 | 2 | 0 | 0 | -2 | -1 | -1.5012e+15 | 2 | 0 / -2 | -1 | 0.25 | -1 | 232 | -16.3 |
| london_orb | XMRUSD | M1 | SL 1.5xATR, RR 2.0, nofilter, all | 0.267 | 2026-11-21 to 2026-12-12 | 16 | 0 | 0 | -16 | -1 | -2.74153e+14 | 16 | -6 / -10 | -1 | -0.063 | -1 | 142 | -31.6 |
