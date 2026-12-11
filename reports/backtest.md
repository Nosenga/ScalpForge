# ScalpForge backtest (held-out, real spread)

Generated 2026-12-11 19:13 UTC in 1.0 min by `python -m scalpforge.research`. No orders were placed.

Method: MT5 bid candles with each candle's recorded spread. BUY fills at next open + spread, SELL exits on the ask. Stop first if a candle touches both levels; gaps fill at the open. Max hold 60 candles on M1, 36 on M5. Each history is split by time: variants (stop, reward:risk, spread filter, session) are picked on the older 70% and judged only on the newest 30%. **Stress** reruns the pick with spreads 1.5x wider. **Gross** reruns it with zero spread: the edge before any cost, which no account type can beat. **Default** is one fixed variant (SL 1.5xATR, RR 1.5, no filter, all hours) with no tuning at all.

How to read it: results in R (multiples of the amount risked). **t** is average R over its standard error; 50 combinations were tested, so a few will reach t 2 by luck alone. A **candidate** needs 100+ held-out trades, average R > 0, t >= 2, and a positive average under 1.5x spread.

## Summary

- Tuned picks on held-out data: 9303 trades, **-1665.3R** (-0.179R per trade)
- Untuned default on held-out data: 33401 trades, **-13186.3R** (-0.395R per trade)
- Positive in both tuning and test with 30+ test trades: **3 of 50**
- Candidates (pass every bar above): **0** — nothing showed a reliable edge after costs

## By strategy (held-out)

| Strategy | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| ema_pullback | 3148 | -657.4 | -0.209 | 10837 | -4561.8 | -0.421 |
| bb_revert | 1065 | -285.3 | -0.268 | 3547 | -1322.6 | -0.373 |
| donchian_break | 2573 | -363.3 | -0.141 | 8160 | -3147.4 | -0.386 |
| rsi2_trend | 2061 | -261.4 | -0.127 | 10269 | -3920.6 | -0.382 |
| london_orb | 456 | -97.9 | -0.215 | 588 | -233.9 | -0.398 |

## By symbol (held-out)

| Symbol | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| EURUSD | 1174 | -413.3 | -0.352 | 6528 | -3505.5 | -0.537 |
| GBPUSD | 2499 | -1017.3 | -0.407 | 6498 | -3521.6 | -0.542 |
| USDJPY | 487 | -141.4 | -0.290 | 6517 | -3442.5 | -0.528 |
| XAUUSD | 4104 | +2.2 | +0.001 | 6689 | -317.0 | -0.047 |
| BTCUSD | 1039 | -95.5 | -0.092 | 7169 | -2399.7 | -0.335 |

## By timeframe (held-out)

| Tf | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| M1 | 4809 | -1333.5 | -0.277 | 14782 | -7214.8 | -0.488 |
| M5 | 4494 | -331.8 | -0.074 | 18619 | -5971.5 | -0.321 |

## Every combination (sorted by held-out avg R)

| Strategy | Symbol | TF | Picked on tuning | Tune avg R | Test period | Trades | Win % | PF | Total R | Avg R | t | Max DD R | Buy R / Sell R | Stress avg R | Gross avg R (no spread) | Default avg R | Med spread pts | Move % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ema_pullback | EURUSD | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | 0.137 | 2026-07-21 to 2026-12-11 | 4 | 50 | 2.86 | 2.6 | 0.651 | 0.82 | 1.4 | 1.6 / 1 | 0.627 | 0.697 | -0.48 | 16 | -5.5 |
| bb_revert | EURUSD | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, london_ny | 0.203 | 2026-07-21 to 2026-12-11 | 2 | 100 | inf | 1.2 | 0.619 | 1.84 | 0 | 1 / 0.3 | 0.557 | 0.742 | -0.381 | 16 | -5.5 |
| rsi2_trend | GBPUSD | M5 | SL 2.5xATR, RR 1.5, spr<=10%SL, all | 0.032 | 2026-07-21 to 2026-12-11 | 16 | 68.8 | 3.72 | 8.7 | 0.543 | 2.24 | 1.8 | 5.6 / 3.1 | 0.525 | 0.601 | -0.415 | 19 | -3.4 |
| bb_revert | XAUUSD | M1 | SL 1.0xATR, RR 1.0, spr<=10%SL, london_ny | 0.274 | 2026-11-12 to 2026-12-11 | 39 | 33.3 | 1.5 | 13.1 | 0.336 | 1.05 | 6 | 9.3 / 3.8 | 0.336 | 0.336 | -0.121 | 34 | -6.7 |
| ema_pullback | USDJPY | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, all | -0.09 | 2026-07-21 to 2026-12-11 | 40 | 45 | 1.61 | 12.8 | 0.32 | 1.4 | 5 | 5 / 7.8 | 0.192 | 0.406 | -0.39 | 22 | -1 |
| london_orb | XAUUSD | M1 | SL 2.5xATR, RR 2.0, nofilter, all | -0.142 | 2026-11-12 to 2026-12-11 | 19 | 42.1 | 1.32 | 3.5 | 0.184 | 0.55 | 3.6 | 6.5 / -3 | 0.181 | 0.188 | 0.316 | 34 | -6.7 |
| rsi2_trend | BTCUSD | M1 | SL 1.5xATR, RR 2.0, spr<=20%SL, london_ny | 0.36 | 2026-11-21 to 2026-12-11 | 96 | 37.5 | 1.15 | 8.9 | 0.093 | 0.63 | 10.1 | 4.1 / 4.8 | -0.01 | 0.247 | -0.318 | 39000 | -18.2 |
| donchian_break | EURUSD | M1 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | 0.075 | 2026-11-13 to 2026-12-11 | 17 | 52.9 | 1.12 | 1 | 0.059 | 0.24 | 3 | 1 / -0 | -0.246 | 0.176 | -0.667 | 16 | -2.4 |
| rsi2_trend | BTCUSD | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | 0.057 | 2026-08-30 to 2026-12-11 | 116 | 37.9 | 1.09 | 6.6 | 0.057 | 0.44 | 16.1 | 14.7 / -8.1 | 0.009 | 0.136 | -0.243 | 59898 | -40.6 |
| donchian_break | XAUUSD | M5 | SL 2.5xATR, RR 2.0, spr<=10%SL, all | -0.021 | 2026-07-14 to 2026-12-11 | 589 | 41.8 | 1.05 | 16 | 0.027 | 0.56 | 36.5 | 2.8 / 13.2 | 0.02 | 0.043 | -0.008 | 34 | -8.1 |
| donchian_break | XAUUSD | M1 | SL 2.5xATR, RR 2.0, spr<=10%SL, all | -0.054 | 2026-11-12 to 2026-12-11 | 479 | 38.8 | 1.04 | 11.7 | 0.024 | 0.4 | 26 | -0.1 / 11.8 | -0.004 | 0.078 | -0.011 | 34 | -6.7 |
| ema_pullback | XAUUSD | M1 | SL 2.5xATR, RR 1.5, spr<=10%SL, london_ny | -0.066 | 2026-11-12 to 2026-12-11 | 377 | 42.7 | 1.02 | 4.2 | 0.011 | 0.19 | 31.2 | -8.6 / 12.8 | -0.037 | 0.04 | -0.053 | 34 | -6.7 |
| rsi2_trend | XAUUSD | M5 | SL 2.5xATR, RR 2.0, spr<=10%SL, london_ny | -0.004 | 2026-07-14 to 2026-12-11 | 463 | 40.2 | 1.01 | 2.3 | 0.005 | 0.09 | 18.7 | -28.9 / 31.2 | -0.001 | 0.043 | -0.009 | 34 | -8.1 |
| rsi2_trend | USDJPY | M1 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | -0.347 | 2026-11-13 to 2026-12-11 | 13 | 61.5 | 0.99 | -0 | -0.002 | -0.01 | 3 | 2.7 / -2.7 | -0.027 | 0.296 | -0.68 | 22 | 1 |
| bb_revert | BTCUSD | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, all | 0.049 | 2026-08-30 to 2026-12-11 | 85 | 48.2 | 0.99 | -0.3 | -0.003 | -0.03 | 9.1 | -1.4 / 1.2 | -0.036 | 0.001 | -0.322 | 59898 | -40.6 |
| ema_pullback | BTCUSD | M5 | SL 2.5xATR, RR 2.0, spr<=10%SL, london_ny | 0.105 | 2026-08-30 to 2026-12-11 | 142 | 44.4 | 0.99 | -0.6 | -0.005 | -0.05 | 17.1 | -6.2 / 5.6 | -0.062 | 0.081 | -0.312 | 59898 | -40.6 |
| ema_pullback | XAUUSD | M5 | SL 1.0xATR, RR 2.0, spr<=10%SL, all | -0.033 | 2026-07-14 to 2026-12-11 | 1056 | 33.1 | 0.98 | -16.8 | -0.016 | -0.37 | 86.1 | -38.8 / 22 | -0.044 | 0.05 | -0.036 | 34 | -8.1 |
| bb_revert | XAUUSD | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, london_ny | 0.073 | 2026-07-14 to 2026-12-11 | 236 | 50 | 0.95 | -5.3 | -0.022 | -0.36 | 14.6 | 5.8 / -11.1 | -0.046 | 0.005 | -0.09 | 34 | -8.1 |
| london_orb | XAUUSD | M5 | SL 1.0xATR, RR 1.5, spr<=10%SL, all | 0.009 | 2026-07-14 to 2026-12-11 | 92 | 39.1 | 0.96 | -2 | -0.022 | -0.17 | 14 | 3.5 / -5.5 | -0.13 | -0.022 | 0.1 | 34 | -8.1 |
| donchian_break | USDJPY | M5 | SL 2.5xATR, RR 1.5, spr<=10%SL, all | -0.081 | 2026-07-21 to 2026-12-11 | 89 | 42.7 | 0.95 | -2.2 | -0.024 | -0.23 | 10.2 | 9.5 / -11.7 | -0.065 | 0.043 | -0.345 | 22 | -1 |
| rsi2_trend | XAUUSD | M1 | SL 2.5xATR, RR 1.0, spr<=10%SL, all | -0.039 | 2026-11-12 to 2026-12-11 | 754 | 48.4 | 0.94 | -24.5 | -0.033 | -0.91 | 35 | -26.3 / 1.7 | -0.062 | 0.003 | -0.122 | 34 | -6.7 |
| donchian_break | BTCUSD | M1 | SL 2.5xATR, RR 2.0, spr<=20%SL, london_ny | 0.008 | 2026-11-21 to 2026-12-11 | 149 | 32.9 | 0.83 | -16.2 | -0.109 | -1.03 | 29.1 | -4.6 / -11.6 | -0.179 | 0.012 | -0.413 | 39000 | -18.2 |
| rsi2_trend | EURUSD | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | 0.267 | 2026-07-21 to 2026-12-11 | 4 | 25 | 0.81 | -0.5 | -0.119 | -0.17 | 1.5 | -1.5 / 1 | -0.142 | -0.074 | -0.451 | 16 | -5.5 |
| london_orb | EURUSD | M5 | SL 2.5xATR, RR 2.0, nofilter, all | -0.234 | 2026-07-21 to 2026-12-11 | 103 | 31.1 | 0.82 | -12.9 | -0.125 | -0.96 | 22.6 | -11.6 / -1.3 | -0.278 | 0.215 | -0.417 | 16 | -5.5 |
| bb_revert | BTCUSD | M1 | SL 2.5xATR, RR 1.0, spr<=20%SL, london_ny | -0.244 | 2026-11-21 to 2026-12-11 | 69 | 42 | 0.74 | -10.2 | -0.148 | -1.18 | 12.5 | -10.3 / 0 | -0.179 | -0.042 | -0.39 | 39000 | -18.2 |
| ema_pullback | BTCUSD | M1 | SL 1.5xATR, RR 1.0, spr<=20%SL, london_ny | -0 | 2026-11-21 to 2026-12-11 | 95 | 42.1 | 0.73 | -15 | -0.158 | -1.55 | 17 | -10 / -5 | -0.183 | 0.022 | -0.416 | 39000 | -18.2 |
| donchian_break | EURUSD | M5 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.186 | 2026-07-21 to 2026-12-11 | 331 | 33.2 | 0.73 | -53.5 | -0.162 | -2.54 | 60.9 | -37.2 / -16.4 | -0.234 | 0.002 | -0.382 | 16 | -5.5 |
| rsi2_trend | EURUSD | M1 | SL 2.5xATR, RR 1.5, spr<=20%SL, all | 0.07 | 2026-11-13 to 2026-12-11 | 12 | 41.7 | 0.72 | -2 | -0.163 | -0.51 | 6.6 | -0.1 / -1.9 | -0.514 | 0.042 | -0.695 | 16 | -2.4 |
| donchian_break | BTCUSD | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | -0.013 | 2026-08-30 to 2026-12-11 | 168 | 26.8 | 0.72 | -34.4 | -0.205 | -2.01 | 39.4 | -20.4 / -14 | -0.255 | -0.094 | -0.273 | 59898 | -40.6 |
| london_orb | USDJPY | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | -0.161 | 2026-07-21 to 2026-12-11 | 50 | 38 | 0.63 | -10.4 | -0.209 | -1.57 | 17.2 | -5.3 / -5.1 | -0.297 | -0.079 | -0.485 | 22 | -1 |
| london_orb | BTCUSD | M5 | SL 2.5xATR, RR 2.0, nofilter, all | -0.245 | 2026-08-30 to 2026-12-11 | 98 | 29.6 | 0.68 | -21.5 | -0.22 | -1.75 | 31.2 | -8.4 / -13.1 | -0.296 | -0.063 | -0.46 | 59898 | -40.6 |
| ema_pullback | USDJPY | M1 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.182 | 2026-11-13 to 2026-12-11 | 10 | 40 | 0.54 | -2.4 | -0.242 | -0.77 | 3.7 | 0.7 / -3.1 | -0.333 | 0.064 | -0.7 | 22 | 1 |
| donchian_break | GBPUSD | M5 | SL 2.5xATR, RR 2.0, spr<=20%SL, london_ny | -0.133 | 2026-07-21 to 2026-12-11 | 370 | 30.5 | 0.6 | -91.9 | -0.248 | -4.39 | 98.8 | -50.3 / -41.6 | -0.314 | -0.127 | -0.374 | 19 | -3.4 |
| rsi2_trend | USDJPY | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | 0.233 | 2026-07-21 to 2026-12-11 | 40 | 25 | 0.67 | -9.9 | -0.248 | -1.19 | 13.9 | -1 / -8.9 | -0.43 | -0.126 | -0.415 | 22 | -1 |
| ema_pullback | GBPUSD | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, london_ny | -0.152 | 2026-07-21 to 2026-12-11 | 359 | 35.7 | 0.51 | -102.7 | -0.286 | -6.16 | 107.6 | -63.7 / -39.1 | -0.337 | -0.117 | -0.513 | 19 | -3.4 |
| bb_revert | USDJPY | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, london_ny | 0.096 | 2026-07-21 to 2026-12-11 | 22 | 36.4 | 0.42 | -7.6 | -0.346 | -1.93 | 7.9 | -4.4 / -3.2 | -0.364 | -0.218 | -0.409 | 22 | -1 |
| bb_revert | GBPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.415 | 2026-11-13 to 2026-12-11 | 210 | 29.5 | 0.47 | -77.7 | -0.37 | -5.56 | 78 | -46.3 / -31.4 | -0.624 | -0.026 | -0.646 | 19 | -2.4 |
| london_orb | GBPUSD | M5 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.069 | 2026-07-21 to 2026-12-11 | 12 | 25 | 0.47 | -4.8 | -0.397 | -1.17 | 5 | 1 / -5.8 | -0.5 | -0.037 | -0.539 | 19 | -3.4 |
| london_orb | EURUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, all | -0.418 | 2026-11-13 to 2026-12-11 | 21 | 28.6 | 0.4 | -9 | -0.43 | -2.13 | 11 | -4 / -5 | -0.81 | -0.24 | -0.844 | 16 | -2.4 |
| rsi2_trend | GBPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.473 | 2026-11-13 to 2026-12-11 | 547 | 27.1 | 0.36 | -251 | -0.459 | -12.25 | 251 | -124.1 / -126.9 | -0.689 | -0.012 | -0.685 | 19 | -2.4 |
| bb_revert | EURUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.48 | 2026-11-13 to 2026-12-11 | 204 | 25.5 | 0.36 | -96.4 | -0.472 | -7.54 | 99.7 | -61.4 / -35 | -0.648 | -0.047 | -0.744 | 16 | -2.4 |
| ema_pullback | GBPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.509 | 2026-11-13 to 2026-12-11 | 589 | 25 | 0.33 | -295.7 | -0.502 | -14.2 | 295.7 | -152.1 / -143.6 | -0.684 | -0.085 | -0.703 | 19 | -2.4 |
| donchian_break | GBPUSD | M1 | SL 2.5xATR, RR 1.5, nofilter, london_ny | -0.391 | 2026-11-13 to 2026-12-11 | 368 | 20.1 | 0.36 | -185.5 | -0.504 | -9.91 | 187 | -88.2 / -97.3 | -0.67 | -0.074 | -0.731 | 19 | -2.4 |
| bb_revert | USDJPY | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.466 | 2026-11-13 to 2026-12-11 | 191 | 23 | 0.33 | -97.4 | -0.51 | -7.96 | 98.1 | -55.1 / -42.3 | -0.704 | 0.031 | -0.669 | 22 | 1 |
| ema_pullback | EURUSD | M1 | SL 2.5xATR, RR 2.0, nofilter, london_ny | -0.489 | 2026-11-13 to 2026-12-11 | 476 | 18.7 | 0.37 | -243.8 | -0.512 | -10.68 | 244.5 | -123.9 / -119.9 | -0.715 | -0.045 | -0.683 | 16 | -2.4 |
| london_orb | GBPUSD | M1 | SL 2.5xATR, RR 2.0, nofilter, all | -0.199 | 2026-11-13 to 2026-12-11 | 21 | 14.3 | 0.33 | -12 | -0.572 | -2.44 | 15 | -5 / -7 | -0.72 | -0.143 | -1 | 19 | -2.4 |
| london_orb | BTCUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, all | -0.59 | 2026-11-21 to 2026-12-11 | 21 | 19 | 0.24 | -12.8 | -0.612 | -3.49 | 12.8 | -2.7 / -10.1 | -0.81 | -0.238 | -0.75 | 39000 | -18.2 |
| donchian_break | USDJPY | M1 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.044 | 2026-11-13 to 2026-12-11 | 13 | 15.4 | 0.2 | -8.3 | -0.639 | -2.69 | 8.3 | -3 / -5.3 | -0.697 | -0.496 | -0.778 | 22 | 1 |
| bb_revert | GBPUSD | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, london_ny | 0.017 | 2026-07-21 to 2026-12-11 | 7 | 28.6 | 0.06 | -4.7 | -0.67 | -3.14 | 4.7 | -1 / -3.7 | -0.7 | -0.611 | -0.348 | 19 | -3.4 |
| london_orb | USDJPY | M1 | SL 2.5xATR, RR 2.0, nofilter, all | -0.352 | 2026-11-13 to 2026-12-11 | 19 | 5.3 | 0.11 | -16 | -0.842 | -5.33 | 18 | -8 / -8 | -0.842 | -0.526 | -1 | 22 | 1 |
