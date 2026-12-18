# ScalpForge backtest (held-out, real spread)

Generated 2026-12-18 14:11 UTC in 3.9 min by `python -m scalpforge.research`. No orders were placed.

Method: MT5 bid candles (times converted to UTC candle by candle, summer time included). Costs: the candle's spread times the measured real-spread factor (MT5 stores the lowest spread of each candle), slippage on every market fill, swap at each rollover held, no commission on this account (`reports/cost_model.json`). BUY fills at next open + spread, SELL exits on the ask. Stop first if a candle touches both levels; gaps fill at the open. Max hold 60 candles on M1, 36 on M5. Each history is split by time: variants (stop, reward:risk, spread filter, session) are picked on the older 70% and judged only on the newest 30%. **Stress** reruns the pick with spreads 1.5x wider. **Gross** reruns it with zero spread: the edge before any cost, which no account type can beat. **Default** is one fixed variant (SL 1.5xATR, RR 1.5, no filter, all hours) with no tuning at all.

How to read it: results in R (multiples of the amount risked). **t** is average R over its standard error; 60 combinations were tested, so a few will reach t 2 by luck alone. A **candidate** needs 100+ held-out trades, average R > 0, t >= 2, and a positive average under 1.5x spread.

## Summary

- Tuned picks on held-out data: 11516 trades, **-3294.6R** (-0.286R per trade)
- Untuned default on held-out data: 38594 trades, **-18957.2R** (-0.491R per trade)
- Positive in both tuning and test with 30+ test trades: **2 of 60**
- Candidates (pass every bar above): **0** — nothing showed a reliable edge after costs

## By strategy (held-out)

| Strategy | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| ema_pullback | 2995 | -909.0 | -0.304 | 10850 | -5683.5 | -0.524 |
| bb_revert | 1096 | -374.8 | -0.342 | 3394 | -1618.5 | -0.477 |
| donchian_break | 2245 | -459.2 | -0.205 | 7976 | -3782.0 | -0.474 |
| rsi2_trend | 2480 | -667.2 | -0.269 | 10153 | -4884.8 | -0.481 |
| london_orb | 364 | -83.9 | -0.230 | 575 | -241.1 | -0.419 |
| ma_cross | 2336 | -800.5 | -0.343 | 5646 | -2747.3 | -0.487 |

## By symbol (held-out)

| Symbol | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| EURUSD | 2148 | -947.5 | -0.441 | 7529 | -4761.4 | -0.632 |
| GBPUSD | 2613 | -1345.0 | -0.515 | 7261 | -4642.9 | -0.639 |
| USDJPY | 1020 | -487.7 | -0.478 | 7015 | -4170.9 | -0.595 |
| XAUUSD | 4698 | -401.0 | -0.085 | 8072 | -1176.3 | -0.146 |
| BTCUSD | 1037 | -113.4 | -0.109 | 8717 | -4205.7 | -0.482 |

## By timeframe (held-out)

| Tf | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| M1 | 6332 | -2686.0 | -0.424 | 16321 | -9920.5 | -0.608 |
| M5 | 5184 | -608.6 | -0.117 | 22273 | -9036.7 | -0.406 |

## Every combination (sorted by held-out avg R)

| Strategy | Symbol | TF | Picked on tuning | Tune avg R | Test period | Trades | Win % | PF | Total R | Avg R | t | Max DD R | Buy R / Sell R | Stress avg R | Gross avg R (no spread) | Default avg R | Med spread pts | Move % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| bb_revert | EURUSD | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, all | 0.26 | 2026-07-28 to 2026-12-18 | 2 | 100 | inf | 1.2 | 0.608 | 1.75 | 0 | 1 / 0.3 | 0.544 | 0.742 | -0.456 | 16 | -5.8 |
| rsi2_trend | GBPUSD | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, all | -0.014 | 2026-07-28 to 2026-12-18 | 13 | 69.2 | 2.01 | 3.3 | 0.252 | 1.11 | 3 | 3.8 / -0.5 | 0.234 | 0.357 | -0.52 | 19 | -3.6 |
| ema_pullback | USDJPY | M5 | SL 1.0xATR, RR 1.0, spr<=20%SL, all | 0.142 | 2026-07-28 to 2026-12-18 | 32 | 59.4 | 1.54 | 6.6 | 0.208 | 1.2 | 2.1 | -1 / 7.7 | -0.079 | 0.369 | -0.474 | 22 | -1.4 |
| rsi2_trend | USDJPY | M1 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | -0.43 | 2026-11-19 to 2026-12-18 | 10 | 60 | 1.65 | 1.5 | 0.155 | 0.63 | 1.2 | 1.6 / -0.1 | -0.099 | 0.265 | -0.798 | 22 | 1.2 |
| rsi2_trend | BTCUSD | M1 | SL 2.5xATR, RR 2.0, spr<=10%SL, all | -0.013 | 2026-11-27 to 2026-12-18 | 41 | 48.8 | 1.27 | 5.5 | 0.133 | 0.68 | 6.9 | -6.5 / 12 | 0.124 | 0.186 | -0.542 | 39000 | -26.3 |
| bb_revert | XAUUSD | M1 | SL 1.0xATR, RR 1.0, spr<=10%SL, london_ny | -0.06 | 2026-11-18 to 2026-12-18 | 33 | 30.3 | 1.13 | 3.2 | 0.097 | 0.3 | 6.5 | 3.2 / -0 | 0.097 | 0.191 | -0.174 | 34 | -2.3 |
| ema_pullback | EURUSD | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | 0.447 | 2026-07-28 to 2026-12-18 | 3 | 33.3 | 1.15 | 0.3 | 0.087 | 0.09 | 1.7 | -0.7 / 1 | 0.055 | 0.697 | -0.561 | 16 | -5.8 |
| london_orb | XAUUSD | M5 | SL 2.5xATR, RR 1.0, nofilter, all | -0.17 | 2026-07-21 to 2026-12-18 | 103 | 52.4 | 1.14 | 6.3 | 0.061 | 0.66 | 8.8 | -2.3 / 8.6 | 0.029 | 0.089 | -0.041 | 34 | -10.5 |
| london_orb | GBPUSD | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | -0.103 | 2026-07-28 to 2026-12-18 | 18 | 55.6 | 1.12 | 1 | 0.055 | 0.23 | 5 | -0.1 / 1.1 | -0.175 | 0.219 | -0.54 | 19 | -3.6 |
| donchian_break | EURUSD | M1 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | -0.04 | 2026-11-19 to 2026-12-18 | 17 | 52.9 | 1.11 | 0.9 | 0.053 | 0.21 | 3.1 | 1 / -0.1 | -0.255 | 0.176 | -0.755 | 16 | -2.5 |
| rsi2_trend | BTCUSD | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | 0.057 | 2026-09-06 to 2026-12-18 | 114 | 37.7 | 1.08 | 6 | 0.053 | 0.4 | 11.3 | 9.8 / -3.8 | -0.042 | 0.123 | -0.328 | 59898 | -44.8 |
| donchian_break | USDJPY | M5 | SL 2.5xATR, RR 1.5, spr<=10%SL, all | -0.07 | 2026-07-28 to 2026-12-18 | 59 | 42.4 | 1.04 | 1 | 0.018 | 0.13 | 6 | 3.6 / -2.5 | 0.01 | 0.052 | -0.404 | 22 | -1.4 |
| donchian_break | XAUUSD | M5 | SL 2.5xATR, RR 1.0, nofilter, all | -0.063 | 2026-07-21 to 2026-12-18 | 711 | 48.2 | 0.96 | -13.3 | -0.019 | -0.53 | 42.1 | -11.6 / -1.7 | -0.029 | 0.036 | -0.046 | 34 | -10.5 |
| ma_cross | XAUUSD | M5 | SL 2.5xATR, RR 1.0, nofilter, all | -0.078 | 2026-07-21 to 2026-12-18 | 497 | 48.7 | 0.93 | -17.2 | -0.035 | -0.78 | 48.1 | -32.9 / 15.7 | -0.048 | 0.04 | -0.044 | 34 | -10.5 |
| bb_revert | GBPUSD | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, all | 0.07 | 2026-07-28 to 2026-12-18 | 4 | 50 | 0.89 | -0.2 | -0.055 | -0.09 | 2 | 1.5 / -1.8 | -0.096 | -0.341 | -0.443 | 19 | -3.6 |
| ema_pullback | USDJPY | M1 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.082 | 2026-11-19 to 2026-12-18 | 9 | 55.6 | 0.85 | -0.5 | -0.055 | -0.17 | 2.9 | 1.6 / -2.1 | -0.34 | 0.114 | -0.792 | 22 | 1.2 |
| bb_revert | XAUUSD | M5 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.029 | 2026-07-21 to 2026-12-18 | 229 | 47.6 | 0.88 | -13.7 | -0.06 | -0.93 | 19.2 | -4.8 / -9 | -0.09 | 0.009 | -0.172 | 34 | -10.5 |
| bb_revert | BTCUSD | M5 | SL 2.5xATR, RR 1.0, spr<=10%SL, all | 0.053 | 2026-09-06 to 2026-12-18 | 86 | 45.3 | 0.86 | -6.2 | -0.072 | -0.68 | 12.8 | -5.2 / -1 | -0.088 | -0.003 | -0.456 | 59898 | -44.8 |
| ma_cross | USDJPY | M5 | SL 1.5xATR, RR 1.0, spr<=20%SL, london_ny | -0.111 | 2026-07-28 to 2026-12-18 | 30 | 46.7 | 0.86 | -2.2 | -0.073 | -0.41 | 4 | 2 / -4.2 | -0.217 | -0.083 | -0.448 | 22 | -1.4 |
| ema_pullback | BTCUSD | M1 | SL 2.5xATR, RR 1.5, spr<=20%SL, all | -0.119 | 2026-11-27 to 2026-12-18 | 185 | 40.5 | 0.85 | -16.3 | -0.088 | -1.04 | 20.9 | -9.1 / -7.2 | -0.155 | 0.049 | -0.606 | 39000 | -26.3 |
| london_orb | EURUSD | M5 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.231 | 2026-07-28 to 2026-12-18 | 28 | 35.7 | 0.86 | -2.6 | -0.091 | -0.37 | 8.3 | -4.4 / 1.8 | -0.126 | 0.129 | -0.371 | 16 | -5.8 |
| rsi2_trend | USDJPY | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | 0.108 | 2026-07-28 to 2026-12-18 | 23 | 30.4 | 0.87 | -2.1 | -0.091 | -0.31 | 6 | 0 / -2.1 | -0.132 | -0.078 | -0.499 | 22 | -1.4 |
| rsi2_trend | XAUUSD | M1 | SL 2.5xATR, RR 1.0, spr<=10%SL, all | -0.13 | 2026-11-18 to 2026-12-18 | 764 | 46.6 | 0.83 | -69.3 | -0.091 | -2.5 | 91.2 | -45.5 / -23.8 | -0.132 | 0.022 | -0.228 | 34 | -2.3 |
| ema_pullback | BTCUSD | M5 | SL 2.5xATR, RR 1.5, spr<=10%SL, london_ny | 0.116 | 2026-09-06 to 2026-12-18 | 149 | 40.9 | 0.81 | -13.9 | -0.093 | -1.14 | 20.8 | -10.8 / -3.1 | -0.14 | -0.023 | -0.399 | 59898 | -44.8 |
| rsi2_trend | XAUUSD | M5 | SL 2.5xATR, RR 1.5, spr<=10%SL, london_ny | -0.073 | 2026-07-21 to 2026-12-18 | 476 | 40.3 | 0.83 | -45.4 | -0.095 | -1.87 | 48.3 | -46.2 / 0.8 | -0.104 | 0.004 | -0.066 | 34 | -10.5 |
| london_orb | XAUUSD | M1 | SL 2.5xATR, RR 2.0, nofilter, all | -0.026 | 2026-11-18 to 2026-12-18 | 21 | 33.3 | 0.84 | -2.4 | -0.114 | -0.38 | 3.9 | 5 / -7.4 | -0.116 | -0.068 | -0.104 | 34 | -2.3 |
| ma_cross | BTCUSD | M5 | SL 2.5xATR, RR 1.5, spr<=10%SL, london_ny | 0.028 | 2026-09-06 to 2026-12-18 | 89 | 37.1 | 0.78 | -10.4 | -0.117 | -1.08 | 11.9 | -13 / 2.6 | -0.136 | 0.001 | -0.304 | 59898 | -44.8 |
| donchian_break | BTCUSD | M5 | SL 1.5xATR, RR 1.0, spr<=10%SL, all | 0.027 | 2026-09-06 to 2026-12-18 | 78 | 44.9 | 0.78 | -9.6 | -0.123 | -1.09 | 14.4 | -8.2 / -1.4 | -0.124 | -0.046 | -0.36 | 59898 | -44.8 |
| donchian_break | XAUUSD | M1 | SL 1.5xATR, RR 2.0, spr<=10%SL, london_ny | -0.097 | 2026-11-18 to 2026-12-18 | 244 | 30.7 | 0.82 | -31.8 | -0.13 | -1.46 | 35.6 | -6.9 / -24.9 | -0.159 | 0.124 | -0.195 | 34 | -2.3 |
| ema_pullback | XAUUSD | M1 | SL 1.0xATR, RR 2.0, spr<=10%SL, all | -0.121 | 2026-11-18 to 2026-12-18 | 191 | 30.4 | 0.82 | -25.3 | -0.132 | -1.29 | 32.5 | -23.1 / -2.1 | -0.185 | 0.067 | -0.206 | 34 | -2.3 |
| ema_pullback | XAUUSD | M5 | SL 1.5xATR, RR 1.0, spr<=10%SL, all | -0.119 | 2026-07-21 to 2026-12-18 | 1145 | 45 | 0.77 | -153.8 | -0.134 | -4.32 | 158 | -63 / -90.8 | -0.157 | -0.002 | -0.122 | 34 | -10.5 |
| ma_cross | XAUUSD | M1 | SL 2.5xATR, RR 1.5, spr<=10%SL, london_ny | -0.133 | 2026-11-18 to 2026-12-18 | 284 | 38 | 0.79 | -38.3 | -0.135 | -1.95 | 43.9 | -12.7 / -25.6 | -0.201 | 0.014 | -0.233 | 34 | -2.3 |
| bb_revert | BTCUSD | M1 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | -0.345 | 2026-11-27 to 2026-12-18 | 76 | 42.1 | 0.72 | -12.5 | -0.164 | -1.37 | 15.6 | -8.7 / -3.7 | -0.241 | -0.029 | -0.625 | 39000 | -26.3 |
| donchian_break | EURUSD | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | -0.196 | 2026-07-28 to 2026-12-18 | 372 | 41.1 | 0.7 | -61.2 | -0.165 | -3.39 | 66.5 | -35.3 / -25.9 | -0.258 | -0.029 | -0.453 | 16 | -5.8 |
| ma_cross | BTCUSD | M1 | SL 2.5xATR, RR 2.0, spr<=20%SL, london_ny | -0.237 | 2026-11-27 to 2026-12-18 | 81 | 33.3 | 0.74 | -13.5 | -0.167 | -1.22 | 19.8 | -1.5 / -12 | -0.188 | 0.051 | -0.669 | 39000 | -26.3 |
| donchian_break | BTCUSD | M1 | SL 2.5xATR, RR 2.0, spr<=10%SL, all | 0.015 | 2026-11-27 to 2026-12-18 | 47 | 27.7 | 0.7 | -10.1 | -0.214 | -1.13 | 11 | -6.8 / -3.3 | -0.233 | -0.12 | -0.601 | 39000 | -26.3 |
| bb_revert | USDJPY | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, london_ny | -0.078 | 2026-07-28 to 2026-12-18 | 100 | 39 | 0.59 | -22.4 | -0.224 | -2.46 | 22.4 | -11.6 / -10.8 | -0.314 | 0.051 | -0.558 | 22 | -1.4 |
| london_orb | BTCUSD | M5 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.33 | 2026-09-06 to 2026-12-18 | 72 | 31.9 | 0.65 | -16.7 | -0.232 | -1.68 | 19 | -9.6 / -7.2 | -0.262 | -0.183 | -0.466 | 59898 | -44.8 |
| london_orb | USDJPY | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, all | -0.17 | 2026-07-28 to 2026-12-18 | 41 | 39 | 0.57 | -9.8 | -0.239 | -1.7 | 12.2 | -4.6 / -5.2 | -0.253 | -0.186 | -0.449 | 22 | -1.4 |
| ma_cross | EURUSD | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, london_ny | -0.1 | 2026-07-28 to 2026-12-18 | 149 | 35.6 | 0.49 | -46.1 | -0.309 | -4.23 | 49.6 | -30.5 / -15.6 | -0.371 | -0.054 | -0.629 | 16 | -5.8 |
| ema_pullback | GBPUSD | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, london_ny | -0.186 | 2026-07-28 to 2026-12-18 | 252 | 34.5 | 0.48 | -78.8 | -0.313 | -5.67 | 79.5 | -46.8 / -32 | -0.382 | -0.118 | -0.633 | 19 | -3.6 |
| donchian_break | GBPUSD | M5 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.166 | 2026-07-28 to 2026-12-18 | 297 | 26.9 | 0.5 | -97.1 | -0.327 | -5.42 | 100.5 | -54.8 / -42.2 | -0.382 | -0.132 | -0.463 | 19 | -3.6 |
| ma_cross | EURUSD | M1 | SL 2.5xATR, RR 2.0, nofilter, london_ny | -0.523 | 2026-11-19 to 2026-12-18 | 351 | 20.8 | 0.44 | -159 | -0.453 | -7.37 | 161 | -80.4 / -78.7 | -0.731 | 0.027 | -0.786 | 16 | -2.5 |
| london_orb | EURUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, all | -0.342 | 2026-11-19 to 2026-12-18 | 21 | 28.6 | 0.38 | -9.7 | -0.461 | -2.23 | 10.7 | -6.5 / -3.2 | -0.753 | -0.049 | -0.897 | 16 | -2.5 |
| bb_revert | EURUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.59 | 2026-11-19 to 2026-12-18 | 195 | 25.1 | 0.33 | -100 | -0.513 | -7.89 | 100 | -56.1 / -43.9 | -0.732 | 0.013 | -0.816 | 16 | -2.5 |
| rsi2_trend | EURUSD | M1 | SL 2.5xATR, RR 1.5, nofilter, london_ny | -0.567 | 2026-11-19 to 2026-12-18 | 505 | 21.6 | 0.36 | -259.9 | -0.515 | -11.55 | 264.9 | -138.3 / -121.7 | -0.784 | 0.054 | -0.82 | 16 | -2.5 |
| ma_cross | GBPUSD | M1 | SL 2.5xATR, RR 1.5, nofilter, london_ny | -0.589 | 2026-11-19 to 2026-12-18 | 332 | 19.6 | 0.34 | -179.6 | -0.541 | -10.09 | 179.6 | -112.2 / -67.5 | -0.786 | 0.017 | -0.858 | 19 | -2.3 |
| donchian_break | GBPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.519 | 2026-11-19 to 2026-12-18 | 409 | 23 | 0.29 | -230.9 | -0.565 | -13.44 | 230.9 | -109.2 / -121.7 | -0.77 | -0.034 | -0.86 | 19 | -2.3 |
| bb_revert | GBPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.551 | 2026-11-19 to 2026-12-18 | 200 | 21.5 | 0.29 | -113.5 | -0.567 | -9.08 | 116.1 | -60.8 / -52.7 | -0.725 | -0.009 | -0.745 | 19 | -2.3 |
| rsi2_trend | GBPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.612 | 2026-11-19 to 2026-12-18 | 531 | 22.6 | 0.28 | -304 | -0.573 | -15.67 | 304 | -159 / -145 | -0.798 | 0.038 | -0.796 | 19 | -2.3 |
| ema_pullback | GBPUSD | M1 | SL 2.5xATR, RR 2.0, nofilter, london_ny | -0.629 | 2026-11-19 to 2026-12-18 | 527 | 15.7 | 0.3 | -318.7 | -0.605 | -13.94 | 318.7 | -164.9 / -153.8 | -0.815 | -0.026 | -0.784 | 19 | -2.3 |
| ema_pullback | EURUSD | M1 | SL 2.5xATR, RR 2.0, nofilter, london_ny | -0.558 | 2026-11-19 to 2026-12-18 | 502 | 16.3 | 0.29 | -308.6 | -0.615 | -13.79 | 309.5 | -161.6 / -147 | -0.792 | -0.02 | -0.828 | 16 | -2.5 |
| ma_cross | USDJPY | M1 | SL 2.5xATR, RR 1.0, nofilter, all | -0.581 | 2026-11-19 to 2026-12-18 | 514 | 20 | 0.23 | -325.4 | -0.633 | -17.97 | 329.1 | -163.2 / -162.2 | -0.841 | 0.007 | -0.75 | 22 | 1.2 |
| donchian_break | USDJPY | M1 | SL 2.5xATR, RR 2.0, spr<=20%SL, all | -0.046 | 2026-11-19 to 2026-12-18 | 11 | 9.1 | 0.22 | -7.1 | -0.645 | -2.31 | 7.1 | -2 / -5.1 | -0.654 | -0.591 | -0.875 | 22 | 1.2 |
| bb_revert | USDJPY | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.59 | 2026-11-19 to 2026-12-18 | 171 | 17.5 | 0.23 | -110.7 | -0.647 | -10.2 | 111 | -64.2 / -46.5 | -0.855 | 0.026 | -0.828 | 22 | 1.2 |
| london_orb | BTCUSD | M1 | SL 1.5xATR, RR 1.5, nofilter, all | -0.601 | 2026-11-27 to 2026-12-18 | 19 | 10.5 | 0.16 | -15.7 | -0.825 | -4.39 | 15.7 | -2.9 / -12.8 | -0.962 | -0.083 | -0.825 | 39000 | -26.3 |
| london_orb | USDJPY | M1 | SL 2.5xATR, RR 1.0, nofilter, all | -0.581 | 2026-11-19 to 2026-12-18 | 20 | 10 | 0.11 | -16.6 | -0.83 | -5.93 | 16.6 | -10.3 / -6.3 | -1.034 | -0.048 | -1.048 | 22 | 1.2 |
| london_orb | GBPUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, all | -0.343 | 2026-11-19 to 2026-12-18 | 21 | 9.5 | 0.1 | -17.7 | -0.842 | -6.3 | 18.7 | -8.4 / -9.3 | -0.938 | -0.429 | -1.05 | 19 | -2.3 |
| rsi2_trend | EURUSD | M5 | SL 1.0xATR, RR 2.0, spr<=20%SL, london_ny | 0.234 | 2026-07-28 to 2026-12-18 | 3 | 0 | 0 | -2.8 | -0.941 | -12.71 | 2.8 | -1.8 / -1 | -0.973 | -0.074 | -0.529 | 16 | -5.8 |
| ma_cross | GBPUSD | M5 | SL 1.5xATR, RR 1.5, spr<=20%SL, london_ny | -0.042 | 2026-07-28 to 2026-12-18 | 9 | 0 | 0 | -8.8 | -0.976 | -27.15 | 8.8 | -5.7 / -3 | -1.012 | -0.033 | -0.592 | 19 | -3.6 |
