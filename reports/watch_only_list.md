# Watch-only jobs (2026-12-18)

Every indices/futures/commodities combo from `backtest_indices.md` with a win rate above 40% on the held-out
period and at least 30 test trades: 44 jobs, saved as the `watch` list in `state/strategies.json`.
They paper-trade (stop, target and time exit checked on the live bid/ask every poll) and never send an order.
The Strategy jobs table shows each one's paper results.

## Made money in the backtest (22)

| Strategy | Symbol | TF | Test trades | Win % | Avg R |
|---|---|---|---|---|---|
| london_orb | GER40.F | M5 | 34 | 47.1 | +0.383 |
| london_orb | GER40 | M5 | 97 | 40.2 | +0.206 |
| ma_cross | US500.F | M5 | 121 | 43.0 | +0.197 |
| rsi2_trend | GER40.F | M1 | 47 | 46.8 | +0.159 |
| ma_cross | GER40 | M5 | 356 | 49.4 | +0.119 |
| ma_cross | US500.F | M1 | 129 | 41.1 | +0.089 |
| bb_revert | USA500 | M5 | 237 | 54.9 | +0.081 |
| ema_pullback | UK100 | M1 | 51 | 45.1 | +0.073 |
| bb_revert | JPN225 | M5 | 202 | 54.5 | +0.065 |
| donchian_break | JPN225 | M5 | 564 | 41.8 | +0.064 |
| bb_revert | USA100 | M1 | 218 | 52.8 | +0.064 |
| ema_pullback | JPN225 | M1 | 80 | 42.5 | +0.063 |
| rsi2_trend | US30.F | M1 | 109 | 43.1 | +0.057 |
| donchian_break | AUS200 | M5 | 158 | 44.3 | +0.051 |
| ma_cross | UK100 | M5 | 55 | 41.8 | +0.033 |
| ma_cross | US30.F | M1 | 72 | 51.4 | +0.028 |
| ma_cross | JPN225 | M5 | 162 | 51.2 | +0.025 |
| bb_revert | USA100 | M5 | 236 | 53.0 | +0.010 |
| ema_pullback | US100.F | M5 | 765 | 44.4 | +0.004 |
| donchian_break | GER40 | M5 | 544 | 40.8 | +0.004 |
| donchian_break | GER40.F | M5 | 615 | 51.1 | +0.004 |
| donchian_break | JPN225 | M1 | 428 | 50.0 | +0.002 |

## Won more than 40% of trades but LOST money (22)

Winning often does not mean making money: these lose more on losing trades than they make on winners.

| Strategy | Symbol | TF | Test trades | Win % | Avg R |
|---|---|---|---|---|---|
| ema_pullback | GER40.F | M5 | 169 | 40.2 | -0.007 |
| bb_revert | US30.F | M1 | 54 | 48.1 | -0.010 |
| ema_pullback | USA100 | M5 | 727 | 41.3 | -0.014 |
| rsi2_trend | USA30 | M5 | 606 | 40.3 | -0.015 |
| bb_revert | US100.F | M5 | 235 | 51.9 | -0.017 |
| bb_revert | USA30 | M1 | 176 | 47.7 | -0.028 |
| bb_revert | USOIL.S | M5 | 165 | 49.1 | -0.032 |
| london_orb | UKOIL | M5 | 88 | 48.9 | -0.038 |
| ma_cross | USA100 | M5 | 323 | 40.2 | -0.040 |
| ema_pullback | USA30 | M5 | 608 | 40.5 | -0.045 |
| donchian_break | USA500 | M1 | 200 | 46.5 | -0.070 |
| bb_revert | USOIL | M5 | 129 | 46.5 | -0.073 |
| ema_pullback | US30.F | M5 | 336 | 40.2 | -0.080 |
| bb_revert | UK100 | M5 | 210 | 45.2 | -0.093 |
| ma_cross | XAGUSD | M1 | 113 | 45.1 | -0.100 |
| ma_cross | JPN225 | M1 | 96 | 44.8 | -0.104 |
| ma_cross | AUS200 | M5 | 211 | 44.5 | -0.112 |
| bb_revert | GER40.F | M5 | 336 | 41.7 | -0.134 |
| ema_pullback | XAGUSD | M1 | 191 | 42.9 | -0.144 |
| bb_revert | GER40 | M1 | 221 | 41.2 | -0.158 |
| bb_revert | HK50 | M1 | 38 | 44.7 | -0.184 |
| bb_revert | HK50 | M5 | 323 | 41.8 | -0.188 |
