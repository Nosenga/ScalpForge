# Limit and stop orders vs market orders (2026-12-21)

Script: `reports/scripts/pending_test.py`. No orders were placed. All rows: `pending_orders.csv`.

**Question:** do ScalpForge's signals do better entered with a buy/sell limit (wait for a better price) or a buy/sell stop (wait for the move to continue) than at market?

**Method:** 6 strategies x 23 symbols x M1/M5, same walk-forward and costs as `walkforward.py`. In each round the setup is picked with market entries on the 2 earlier windows, the order distance (limit 0.25/0.5/1 ATR, stop 0.1/0.25/0.5 ATR) and expiry (3 or 12 candles) are picked on the same windows, then all three entries trade the next window untouched, so only the entry differs. Buys fill on the ask, sells on the bid; stop orders pay slippage, limits don't. Stop loss and target keep the same distance from the fill.

Inside the candle that fills an order, a stop loss that is touched counts as a loss and a limit order's target does not count (worst case). *Best case* ignores a stop order's stop loss in that one candle.

## Result

**0 of 598 pending-order combinations passed** (and 0 of 276 at market).

| Entry | Orders placed | Filled | Trades | Avg R per trade | Best case | Before costs | Total R |
|---|---|---|---|---|---|---|---|
| Market (today) | 125662 | 100% | 125662 | -0.248 | -0.248 | -0.003 | -31163 |
| Limit | 131459 | 67% | 88113 | -0.216 | -0.216 | -0.016 | -19059 |
| Stop | 129466 | 85% | 110435 | -0.243 | -0.229 | +0.009 | -26837 |
| Stop resting at the Donchian high/low | 170293 | 20% | 34485 | -0.240 | -0.215 | +0.002 | -8281 |

- **Limits lose a little less** per trade, and less in total because a third never fill. Before costs they are slightly worse than market: the trades that run away in your favour are the ones a limit misses.
- **Stops** are about the same as market entries.
- **The resting breakout stop** beat waiting for the close on gold M5 by +0.012R, which is noise, and was no better across all symbols.

## Gold, USDJPY and Bitcoin

| Strategy | Symbol | TF | Entry | Trades | Win % | Avg R | 95% CI | Windows + |
|---|---|---|---|---|---|---|---|---|
| bb_revert | BTCUSD | M1 | limit | 358 | 29.9 | -0.397 | -0.504 to -0.289 | 0/4 |
| bb_revert | BTCUSD | M1 | market | 490 | 29.8 | -0.401 | -0.491 to -0.310 | 0/4 |
| bb_revert | BTCUSD | M1 | stop | 421 | 29.5 | -0.416 | -0.512 to -0.319 | 0/4 |
| donchian_break | BTCUSD | M1 | limit | 220 | 35.0 | -0.148 | -0.312 to +0.016 | 0/4 |
| donchian_break | BTCUSD | M1 | market | 278 | 33.1 | -0.116 | -0.268 to +0.037 | 2/4 |
| donchian_break | BTCUSD | M1 | range_stop | 361 | 32.4 | -0.162 | -0.293 to -0.032 | 1/4 |
| donchian_break | BTCUSD | M1 | stop | 244 | 32.4 | -0.108 | -0.271 to +0.056 | 1/4 |
| ema_pullback | BTCUSD | M1 | limit | 226 | 39.4 | -0.127 | -0.274 to +0.020 | 0/4 |
| ema_pullback | BTCUSD | M1 | market | 311 | 42.8 | -0.074 | -0.198 to +0.050 | 0/4 |
| ema_pullback | BTCUSD | M1 | stop | 255 | 47.5 | +0.053 | -0.088 to +0.193 | 3/4 |
| london_orb | BTCUSD | M1 | limit | 35 | 11.4 | -0.811 | -1.090 to -0.531 | 0/4 |
| london_orb | BTCUSD | M1 | market | 41 | 12.2 | -0.789 | -1.054 to -0.525 | 0/4 |
| london_orb | BTCUSD | M1 | stop | 36 | 8.3 | -0.884 | -1.122 to -0.645 | 0/4 |
| ma_cross | BTCUSD | M1 | limit | 124 | 44.4 | -0.144 | -0.318 to +0.030 | 0/4 |
| ma_cross | BTCUSD | M1 | market | 164 | 40.2 | -0.203 | -0.353 to -0.053 | 0/4 |
| ma_cross | BTCUSD | M1 | stop | 133 | 42.9 | -0.149 | -0.317 to +0.019 | 0/4 |
| rsi2_trend | BTCUSD | M1 | limit | 164 | 50.6 | -0.003 | -0.156 to +0.151 | 2/4 |
| rsi2_trend | BTCUSD | M1 | market | 200 | 47.0 | -0.062 | -0.201 to +0.077 | 1/4 |
| rsi2_trend | BTCUSD | M1 | stop | 167 | 46.1 | -0.057 | -0.209 to +0.095 | 1/4 |
| bb_revert | BTCUSD | M5 | limit | 206 | 44.2 | -0.123 | -0.261 to +0.014 | 1/4 |
| bb_revert | BTCUSD | M5 | market | 274 | 42.0 | -0.154 | -0.270 to -0.038 | 0/4 |
| bb_revert | BTCUSD | M5 | stop | 249 | 42.2 | -0.139 | -0.261 to -0.017 | 0/4 |
| donchian_break | BTCUSD | M5 | limit | 195 | 41.0 | -0.013 | -0.168 to +0.142 | 3/4 |
| donchian_break | BTCUSD | M5 | market | 223 | 39.9 | -0.034 | -0.183 to +0.115 | 1/4 |
| donchian_break | BTCUSD | M5 | range_stop | 356 | 44.7 | -0.021 | -0.130 to +0.087 | 2/4 |
| donchian_break | BTCUSD | M5 | stop | 204 | 40.7 | -0.020 | -0.176 to +0.136 | 2/4 |
| ema_pullback | BTCUSD | M5 | limit | 207 | 41.1 | -0.130 | -0.275 to +0.015 | 2/4 |
| ema_pullback | BTCUSD | M5 | market | 235 | 40.0 | -0.136 | -0.269 to -0.003 | 1/4 |
| ema_pullback | BTCUSD | M5 | stop | 200 | 39.0 | -0.157 | -0.302 to -0.011 | 1/4 |
| london_orb | BTCUSD | M5 | limit | 145 | 30.3 | -0.348 | -0.519 to -0.176 | 0/4 |
| london_orb | BTCUSD | M5 | market | 199 | 27.6 | -0.357 | -0.509 to -0.205 | 1/4 |
| london_orb | BTCUSD | M5 | stop | 182 | 28.0 | -0.348 | -0.508 to -0.188 | 0/4 |
| ma_cross | BTCUSD | M5 | limit | 261 | 39.1 | -0.152 | -0.272 to -0.033 | 2/4 |
| ma_cross | BTCUSD | M5 | market | 342 | 39.5 | -0.175 | -0.279 to -0.071 | 1/4 |
| ma_cross | BTCUSD | M5 | stop | 268 | 40.7 | -0.177 | -0.296 to -0.059 | 1/4 |
| rsi2_trend | BTCUSD | M5 | limit | 189 | 38.1 | -0.188 | -0.337 to -0.040 | 0/4 |
| rsi2_trend | BTCUSD | M5 | market | 239 | 40.2 | -0.137 | -0.272 to -0.002 | 0/4 |
| rsi2_trend | BTCUSD | M5 | stop | 218 | 43.1 | -0.084 | -0.225 to +0.057 | 1/4 |
| bb_revert | USDJPY | M1 | limit | 262 | 19.1 | -0.630 | -0.732 to -0.529 | 0/4 |
| bb_revert | USDJPY | M1 | market | 424 | 18.2 | -0.641 | -0.720 to -0.562 | 0/4 |
| bb_revert | USDJPY | M1 | stop | 358 | 20.1 | -0.605 | -0.693 to -0.517 | 0/4 |
| donchian_break | USDJPY | M1 | limit | 721 | 17.8 | -0.652 | -0.710 to -0.594 | 0/4 |
| donchian_break | USDJPY | M1 | market | 1084 | 17.3 | -0.670 | -0.716 to -0.623 | 0/4 |
| donchian_break | USDJPY | M1 | range_stop | 915 | 14.5 | -0.693 | -0.747 to -0.639 | 0/4 |
| donchian_break | USDJPY | M1 | stop | 895 | 18.1 | -0.652 | -0.705 to -0.600 | 0/4 |
| ema_pullback | USDJPY | M1 | limit | 1181 | 19.1 | -0.618 | -0.667 to -0.569 | 0/4 |
| ema_pullback | USDJPY | M1 | market | 1842 | 19.2 | -0.616 | -0.655 to -0.576 | 0/4 |
| ema_pullback | USDJPY | M1 | stop | 1598 | 20.2 | -0.586 | -0.630 to -0.542 | 0/4 |
| london_orb | USDJPY | M1 | limit | 25 | 4.0 | -0.944 | -1.144 to -0.744 | 0/4 |
| london_orb | USDJPY | M1 | market | 32 | 12.5 | -0.727 | -1.024 to -0.431 | 0/4 |
| london_orb | USDJPY | M1 | stop | 27 | 14.8 | -0.668 | -1.015 to -0.320 | 0/4 |
| ma_cross | USDJPY | M1 | limit | 609 | 20.0 | -0.628 | -0.692 to -0.564 | 0/4 |
| ma_cross | USDJPY | M1 | market | 1098 | 21.1 | -0.607 | -0.655 to -0.558 | 0/4 |
| ma_cross | USDJPY | M1 | stop | 941 | 21.6 | -0.591 | -0.644 to -0.538 | 0/4 |
| rsi2_trend | USDJPY | M1 | limit | 1055 | 20.9 | -0.583 | -0.636 to -0.530 | 0/4 |
| rsi2_trend | USDJPY | M1 | market | 1426 | 19.6 | -0.605 | -0.650 to -0.560 | 0/4 |
| rsi2_trend | USDJPY | M1 | stop | 1263 | 20.1 | -0.595 | -0.643 to -0.548 | 0/4 |
| bb_revert | USDJPY | M5 | limit | 154 | 41.6 | -0.153 | -0.302 to -0.004 | 0/4 |
| bb_revert | USDJPY | M5 | market | 197 | 38.6 | -0.224 | -0.356 to -0.091 | 0/4 |
| bb_revert | USDJPY | M5 | stop | 153 | 37.9 | -0.192 | -0.347 to -0.037 | 0/4 |
| donchian_break | USDJPY | M5 | limit | 69 | 42.0 | -0.009 | -0.262 to +0.244 | 2/4 |
| donchian_break | USDJPY | M5 | market | 94 | 42.6 | +0.028 | -0.192 to +0.247 | 2/4 |
| donchian_break | USDJPY | M5 | range_stop | 80 | 48.8 | +0.094 | -0.140 to +0.328 | 3/4 |
| donchian_break | USDJPY | M5 | stop | 68 | 48.5 | +0.159 | -0.109 to +0.426 | 3/4 |
| ema_pullback | USDJPY | M5 | limit | 147 | 43.5 | -0.145 | -0.293 to +0.003 | 0/4 |
| ema_pullback | USDJPY | M5 | market | 176 | 42.0 | -0.146 | -0.280 to -0.012 | 0/4 |
| ema_pullback | USDJPY | M5 | stop | 121 | 44.6 | -0.124 | -0.290 to +0.042 | 0/4 |
| london_orb | USDJPY | M5 | limit | 97 | 36.1 | -0.284 | -0.463 to -0.106 | 0/4 |
| london_orb | USDJPY | M5 | market | 133 | 31.6 | -0.374 | -0.520 to -0.228 | 0/4 |
| london_orb | USDJPY | M5 | stop | 122 | 34.4 | -0.305 | -0.461 to -0.149 | 0/4 |
| ma_cross | USDJPY | M5 | limit | 49 | 38.8 | -0.174 | -0.461 to +0.112 | 0/4 |
| ma_cross | USDJPY | M5 | market | 61 | 41.0 | -0.156 | -0.407 to +0.095 | 0/4 |
| ma_cross | USDJPY | M5 | stop | 54 | 40.7 | -0.107 | -0.373 to +0.159 | 1/4 |
| rsi2_trend | USDJPY | M5 | limit | 72 | 37.5 | -0.097 | -0.356 to +0.162 | 1/4 |
| rsi2_trend | USDJPY | M5 | market | 92 | 39.1 | -0.047 | -0.276 to +0.183 | 2/4 |
| rsi2_trend | USDJPY | M5 | stop | 72 | 30.6 | -0.276 | -0.522 to -0.031 | 1/4 |
| bb_revert | XAUUSD | M1 | limit | 197 | 41.1 | -0.130 | -0.291 to +0.031 | 0/4 |
| bb_revert | XAUUSD | M1 | market | 275 | 42.5 | -0.092 | -0.229 to +0.045 | 0/4 |
| bb_revert | XAUUSD | M1 | stop | 261 | 43.7 | -0.078 | -0.215 to +0.059 | 0/4 |
| donchian_break | XAUUSD | M1 | limit | 477 | 36.3 | -0.108 | -0.220 to +0.005 | 1/4 |
| donchian_break | XAUUSD | M1 | market | 594 | 33.7 | -0.170 | -0.270 to -0.070 | 0/4 |
| donchian_break | XAUUSD | M1 | range_stop | 636 | 34.7 | -0.162 | -0.256 to -0.067 | 0/4 |
| donchian_break | XAUUSD | M1 | stop | 503 | 35.6 | -0.117 | -0.227 to -0.007 | 1/4 |
| ema_pullback | XAUUSD | M1 | limit | 392 | 41.3 | -0.051 | -0.171 to +0.069 | 2/4 |
| ema_pullback | XAUUSD | M1 | market | 673 | 36.4 | -0.192 | -0.280 to -0.103 | 0/4 |
| ema_pullback | XAUUSD | M1 | stop | 635 | 37.8 | -0.151 | -0.244 to -0.059 | 0/4 |
| london_orb | XAUUSD | M1 | limit | 41 | 41.5 | -0.017 | -0.412 to +0.379 | 1/4 |
| london_orb | XAUUSD | M1 | market | 45 | 33.3 | -0.228 | -0.590 to +0.133 | 1/4 |
| london_orb | XAUUSD | M1 | stop | 43 | 32.6 | -0.250 | -0.617 to +0.118 | 1/4 |
| ma_cross | XAUUSD | M1 | limit | 320 | 39.4 | -0.028 | -0.168 to +0.111 | 1/4 |
| ma_cross | XAUUSD | M1 | market | 574 | 36.8 | -0.093 | -0.197 to +0.011 | 2/4 |
| ma_cross | XAUUSD | M1 | stop | 485 | 35.5 | -0.145 | -0.255 to -0.034 | 1/4 |
| rsi2_trend | XAUUSD | M1 | limit | 717 | 44.2 | -0.090 | -0.169 to -0.011 | 1/4 |
| rsi2_trend | XAUUSD | M1 | market | 892 | 40.6 | -0.145 | -0.218 to -0.072 | 0/4 |
| rsi2_trend | XAUUSD | M1 | stop | 722 | 39.8 | -0.179 | -0.258 to -0.100 | 0/4 |
| bb_revert | XAUUSD | M5 | limit | 444 | 44.6 | -0.087 | -0.184 to +0.010 | 0/4 |
| bb_revert | XAUUSD | M5 | market | 619 | 45.6 | -0.058 | -0.141 to +0.026 | 0/4 |
| bb_revert | XAUUSD | M5 | stop | 501 | 43.9 | -0.066 | -0.157 to +0.026 | 0/4 |
| donchian_break | XAUUSD | M5 | limit | 1049 | 46.2 | -0.039 | -0.099 to +0.021 | 0/4 |
| donchian_break | XAUUSD | M5 | market | 1404 | 47.9 | -0.020 | -0.071 to +0.031 | 1/4 |
| donchian_break | XAUUSD | M5 | range_stop | 1387 | 45.9 | -0.008 | -0.064 to +0.047 | 2/4 |
| donchian_break | XAUUSD | M5 | stop | 1237 | 48.0 | -0.021 | -0.076 to +0.033 | 2/4 |
| ema_pullback | XAUUSD | M5 | limit | 1139 | 38.0 | -0.073 | -0.144 to -0.001 | 0/4 |
| ema_pullback | XAUUSD | M5 | market | 2026 | 37.2 | -0.123 | -0.176 to -0.070 | 0/4 |
| ema_pullback | XAUUSD | M5 | stop | 1789 | 38.3 | -0.102 | -0.159 to -0.044 | 0/4 |
| london_orb | XAUUSD | M5 | limit | 136 | 38.2 | -0.079 | -0.280 to +0.122 | 1/4 |
| london_orb | XAUUSD | M5 | market | 228 | 34.6 | -0.185 | -0.331 to -0.038 | 1/4 |
| london_orb | XAUUSD | M5 | stop | 174 | 34.5 | -0.188 | -0.355 to -0.020 | 1/4 |
| ma_cross | XAUUSD | M5 | limit | 667 | 39.1 | -0.061 | -0.152 to +0.030 | 1/4 |
| ma_cross | XAUUSD | M5 | market | 917 | 39.4 | -0.062 | -0.140 to +0.016 | 0/4 |
| ma_cross | XAUUSD | M5 | stop | 814 | 41.0 | -0.038 | -0.122 to +0.045 | 0/4 |
| rsi2_trend | XAUUSD | M5 | limit | 1008 | 44.8 | -0.040 | -0.109 to +0.029 | 0/4 |
| rsi2_trend | XAUUSD | M5 | market | 1238 | 42.4 | -0.086 | -0.147 to -0.026 | 0/4 |
| rsi2_trend | XAUUSD | M5 | stop | 1150 | 42.3 | -0.091 | -0.154 to -0.028 | 0/4 |

## Best 15 of all with 100+ trades

| Entry | Strategy | Symbol | TF | Trades | Avg R | 95% CI | Windows + |
|---|---|---|---|---|---|---|---|
| range_stop | donchian_break | US30.F | M1 | 209 | +0.110 | -0.057 to +0.277 | 3/4 |
| limit | ma_cross | US500.F | M1 | 187 | +0.087 | -0.089 to +0.262 | 2/4 |
| limit | ema_pullback | GER40.F | M1 | 147 | +0.062 | -0.113 to +0.238 | 2/4 |
| limit | donchian_break | USA30 | M1 | 177 | +0.058 | -0.122 to +0.239 | 2/4 |
| stop | ema_pullback | BTCUSD | M1 | 255 | +0.053 | -0.088 to +0.193 | 3/4 |
| limit | rsi2_trend | GER40.F | M1 | 148 | +0.043 | -0.158 to +0.244 | 2/4 |
| limit | london_orb | GER40.F | M5 | 106 | +0.041 | -0.199 to +0.281 | 2/4 |
| limit | donchian_break | US30.F | M1 | 154 | +0.034 | -0.167 to +0.235 | 1/4 |
| limit | london_orb | USA100 | M5 | 104 | +0.031 | -0.216 to +0.278 | 2/4 |
| market | ma_cross | USA30 | M1 | 357 | +0.028 | -0.111 to +0.167 | 2/4 |
| limit | donchian_break | UK100 | M5 | 600 | +0.026 | -0.086 to +0.139 | 2/4 |
| stop | donchian_break | US30.F | M1 | 155 | +0.026 | -0.172 to +0.224 | 1/4 |
| market | donchian_break | US30.F | M1 | 180 | +0.020 | -0.166 to +0.207 | 2/4 |
| market | london_orb | GER40.F | M5 | 130 | +0.018 | -0.198 to +0.234 | 2/4 |
| market | donchian_break | UK100 | M5 | 736 | +0.017 | -0.084 to +0.118 | 2/4 |
