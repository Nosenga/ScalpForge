# Mean reversion at the bands, and Blues Chaser with a direction (2026-12-21)

Script: `reports/scripts/mean_reversion.py`. No orders were placed. Costs: real spread, slippage, swap.

## 1. Band snapback

Price closes far outside a 20-candle band, bet on the way back. 216 variants per market: Bollinger (2.5/3 sigma) or Keltner (2.5/3 ATR); enter at the extreme or after the close back inside; no filter, no-trend filter (EMA20 within 1 ATR of EMA100) or calm filter (ATR14 not above 1.2x ATR100); stop 1/1.5/2.5 ATR; target middle band, 1R or 2R. M15 and H1 are built from M5 candles. Tuned on 2 windows, traded untouched on the next, 4 times.

**0 of 92 passed.** All together: 19921 trades, -0.267R per trade. *As described* = 3-sigma Bollinger, no-trend filter, target the middle band, stop 1.5 ATR, no tuning.

### Gold

| Symbol | TF | Trades | Win % | Avg R | 95% CI | Windows + | Before costs | As described | Variants positive |
|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | H1 | 108 | 30.6 | -0.205 | -0.451 to +0.041 | 1/4 | -0.101 | -0.267 (21) | 25/177 |
| XAUUSD | M15 | 155 | 33.5 | +0.079 | -0.177 to +0.336 | 3/4 | +0.118 | -0.016 (98) | 30/216 |
| XAUUSD | M1 | 386 | 35.2 | -0.219 | -0.337 to -0.101 | 0/4 | -0.091 | -0.271 (146) | 0/216 |
| XAUUSD | M5 | 228 | 33.3 | -0.143 | -0.305 to +0.019 | 2/4 | -0.091 | -0.223 (212) | 3/216 |

Gold M15 is the only positive one, but the range includes zero, and only 30 of its 216 variants made money over the test period, so it is most likely luck. It runs watch-only as `band_snap:XAUUSD:M15`, with the rules the last window picked (3-sigma Bollinger, no filter, stop 1 ATR, target the middle band).

### Every market

| Symbol | TF | Trades | Win % | Avg R | 95% CI | Windows + | Before costs | As described | Variants positive |
|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | M15 | 155 | 33.5 | +0.079 | -0.177 to +0.336 | 3/4 | +0.118 | -0.016 (98) | 30/216 |
| EURUSD | H1 | 94 | 47.9 | +0.079 | -0.157 to +0.315 | 3/4 | +0.247 | +0.272 (25) | 94/183 |
| HK50 | H1 | 77 | 49.4 | +0.077 | -0.169 to +0.323 | 2/4 | +0.141 | -0.032 (21) | 63/183 |
| JPN225 | H1 | 73 | 42.5 | +0.058 | -0.246 to +0.361 | 2/4 | +0.125 | -0.159 (17) | 27/165 |
| USA100 | M15 | 86 | 26.7 | +0.046 | -0.340 to +0.433 | 3/4 | +0.249 | +0.139 (76) | 38/216 |
| US500.F | H1 | 70 | 38.6 | +0.008 | -0.299 to +0.315 | 3/4 | +0.019 | -0.050 (19) | 50/171 |
| GER40 | M15 | 65 | 40.0 | +0.000 | -0.313 to +0.313 | 2/4 | +0.082 | -0.010 (67) | 3/216 |
| PLATINUM | M1 | 0 | 0.0 | +0.000 | - to - | 0/4 | +0.000 | +0.000 (0) | 0/0 |
| US100.F | M15 | 93 | 24.7 | -0.011 | -0.373 to +0.351 | 1/4 | +0.251 | +0.132 (81) | 24/216 |
| US100.F | H1 | 52 | 32.7 | -0.027 | -0.364 to +0.311 | 1/4 | +0.016 | -0.010 (21) | 32/171 |
| JPN225 | M15 | 136 | 44.9 | -0.028 | -0.215 to +0.160 | 1/4 | +0.075 | -0.456 (93) | 7/216 |
| US30.F | M15 | 85 | 36.5 | -0.031 | -0.317 to +0.255 | 1/4 | +0.150 | +0.056 (90) | 22/216 |
| AUS200 | M15 | 163 | 42.3 | -0.044 | -0.228 to +0.139 | 1/4 | +0.133 | -0.133 (89) | 4/216 |
| USA30 | M5 | 254 | 38.2 | -0.046 | -0.202 to +0.109 | 1/4 | +0.043 | -0.148 (184) | 0/216 |
| USA30 | M15 | 104 | 33.7 | -0.050 | -0.319 to +0.220 | 2/4 | +0.068 | +0.039 (91) | 20/216 |
| USOIL.S | M15 | 88 | 46.6 | -0.059 | -0.258 to +0.141 | 2/4 | +0.109 | -0.130 (70) | 14/216 |
| GER40.F | M15 | 60 | 38.3 | -0.061 | -0.382 to +0.261 | 2/4 | -0.039 | -0.094 (66) | 0/216 |
| AUS200 | H1 | 93 | 36.6 | -0.065 | -0.341 to +0.210 | 3/4 | +0.093 | -0.362 (11) | 35/180 |
| USA100 | M5 | 427 | 40.3 | -0.086 | -0.196 to +0.023 | 0/4 | +0.009 | -0.184 (206) | 3/216 |
| USA500 | H1 | 80 | 38.8 | -0.089 | -0.355 to +0.176 | 1/4 | -0.029 | +0.148 (23) | 38/178 |
| USA100 | H1 | 78 | 29.5 | -0.091 | -0.394 to +0.212 | 1/4 | -0.021 | +0.084 (19) | 37/174 |
| USA30 | H1 | 94 | 36.2 | -0.102 | -0.352 to +0.147 | 2/4 | -0.047 | -0.091 (31) | 76/198 |
| GBPUSD | M15 | 97 | 39.2 | -0.108 | -0.334 to +0.118 | 0/4 | +0.040 | +0.137 (77) | 6/216 |
| USA500 | M5 | 200 | 33.5 | -0.110 | -0.301 to +0.080 | 1/4 | +0.046 | -0.065 (187) | 0/216 |
| UK100 | M15 | 119 | 37.8 | -0.114 | -0.337 to +0.109 | 2/4 | -0.006 | -0.177 (84) | 8/216 |
| UK100 | M5 | 288 | 36.1 | -0.122 | -0.260 to +0.016 | 1/4 | +0.123 | -0.215 (180) | 1/216 |
| US100.F | M1 | 581 | 42.2 | -0.124 | -0.213 to -0.034 | 1/4 | -0.026 | -0.317 (148) | 0/216 |
| AUS200 | M5 | 376 | 38.3 | -0.128 | -0.256 to +0.001 | 0/4 | +0.102 | -0.418 (206) | 0/216 |
| US30.F | M5 | 497 | 37.8 | -0.135 | -0.236 to -0.033 | 0/4 | +0.037 | -0.179 (190) | 0/216 |
| GER40 | H1 | 67 | 37.3 | -0.141 | -0.404 to +0.121 | 2/4 | -0.119 | -0.248 (13) | 13/170 |
| XAUUSD | M5 | 228 | 33.3 | -0.143 | -0.305 to +0.019 | 2/4 | -0.091 | -0.223 (212) | 3/216 |
| XAGUSD | H1 | 101 | 33.7 | -0.146 | -0.376 to +0.084 | 1/4 | -0.009 | -0.052 (19) | 18/177 |
| JPN225 | M5 | 345 | 35.9 | -0.147 | -0.275 to -0.018 | 0/4 | -0.014 | -0.289 (193) | 0/216 |
| US500.F | M15 | 203 | 34.5 | -0.152 | -0.316 to +0.011 | 2/4 | -0.083 | -0.082 (99) | 15/216 |
| USA100 | M1 | 448 | 39.5 | -0.158 | -0.262 to -0.054 | 0/4 | -0.051 | -0.301 (150) | 1/216 |
| USDJPY | H1 | 81 | 38.3 | -0.166 | -0.397 to +0.065 | 1/4 | -0.042 | -0.065 (28) | 33/180 |
| BTCUSD | M15 | 108 | 38.0 | -0.176 | -0.390 to +0.039 | 0/4 | +0.038 | -0.294 (91) | 0/216 |
| GER40 | M5 | 334 | 36.2 | -0.183 | -0.302 to -0.065 | 0/4 | -0.057 | -0.295 (182) | 0/216 |
| USA500 | M15 | 159 | 31.4 | -0.201 | -0.407 to +0.004 | 2/4 | -0.102 | +0.016 (97) | 21/216 |
| US30.F | H1 | 95 | 28.4 | -0.201 | -0.463 to +0.062 | 2/4 | -0.151 | -0.030 (30) | 60/195 |
| HK50 | M15 | 179 | 30.2 | -0.204 | -0.399 to -0.009 | 0/4 | -0.062 | -0.076 (119) | 0/216 |
| XAUUSD | H1 | 108 | 30.6 | -0.205 | -0.451 to +0.041 | 1/4 | -0.101 | -0.267 (21) | 25/177 |
| USOIL.S | M5 | 197 | 36.5 | -0.207 | -0.359 to -0.055 | 0/4 | -0.000 | -0.359 (202) | 0/216 |
| GBPUSD | H1 | 71 | 35.2 | -0.208 | -0.474 to +0.059 | 2/4 | -0.117 | -0.232 (30) | 24/192 |
| GER40.F | M5 | 396 | 34.6 | -0.209 | -0.316 to -0.101 | 0/4 | -0.068 | -0.324 (187) | 0/216 |
| UK100 | H1 | 79 | 32.9 | -0.217 | -0.469 to +0.035 | 1/4 | -0.152 | -0.174 (20) | 42/180 |
| XAUUSD | M1 | 386 | 35.2 | -0.219 | -0.337 to -0.101 | 0/4 | -0.091 | -0.271 (146) | 0/216 |
| US100.F | M5 | 566 | 36.4 | -0.221 | -0.310 to -0.132 | 1/4 | -0.109 | -0.169 (205) | 0/216 |
| PLATINUM | H1 | 98 | 36.7 | -0.223 | -0.423 to -0.023 | 0/4 | +0.024 | -0.138 (21) | 0/177 |
| USOIL | M15 | 163 | 31.9 | -0.224 | -0.402 to -0.047 | 0/4 | -0.008 | -0.255 (72) | 0/216 |
| EURUSD | M15 | 125 | 35.2 | -0.228 | -0.424 to -0.033 | 1/4 | -0.057 | -0.023 (75) | 3/216 |
| GER40.F | H1 | 62 | 32.3 | -0.229 | -0.541 to +0.082 | 2/4 | -0.206 | -0.218 (18) | 13/170 |
| US500.F | M1 | 591 | 37.6 | -0.239 | -0.325 to -0.153 | 0/4 | -0.050 | -0.471 (146) | 0/216 |
| XAGUSD | M15 | 276 | 33.0 | -0.240 | -0.364 to -0.116 | 0/4 | -0.100 | -0.443 (111) | 0/216 |
| USA30 | M1 | 632 | 34.2 | -0.242 | -0.332 to -0.152 | 0/4 | +0.002 | -0.580 (141) | 0/216 |
| BTCUSD | M5 | 336 | 33.0 | -0.244 | -0.369 to -0.119 | 0/4 | +0.117 | -0.455 (203) | 0/216 |
| COPPER | H1 | 92 | 35.9 | -0.253 | -0.453 to -0.052 | 1/4 | -0.113 | -0.804 (24) | 0/183 |
| JPN225 | M1 | 202 | 29.2 | -0.256 | -0.433 to -0.079 | 0/4 | -0.016 | -0.490 (125) | 0/216 |
| GBPUSD | M5 | 172 | 32.6 | -0.259 | -0.422 to -0.095 | 0/4 | +0.022 | -0.312 (186) | 0/216 |
| USOIL | H1 | 113 | 35.4 | -0.265 | -0.571 to +0.041 | 1/4 | -0.030 | -0.291 (20) | 8/180 |
| USA500 | M1 | 627 | 37.6 | -0.269 | -0.357 to -0.181 | 0/4 | -0.061 | -0.463 (144) | 0/216 |
| US500.F | M5 | 271 | 31.0 | -0.269 | -0.411 to -0.128 | 0/4 | -0.098 | -0.117 (186) | 0/216 |
| GER40.F | M1 | 234 | 27.4 | -0.283 | -0.447 to -0.119 | 1/4 | +0.069 | -0.684 (124) | 0/216 |
| XAGUSD | M5 | 277 | 34.3 | -0.283 | -0.406 to -0.160 | 0/4 | -0.024 | -0.424 (232) | 0/216 |
| HK50 | M5 | 407 | 30.5 | -0.292 | -0.406 to -0.178 | 0/4 | -0.064 | -0.203 (268) | 0/216 |
| USDJPY | M5 | 470 | 28.5 | -0.301 | -0.404 to -0.198 | 0/4 | +0.065 | -0.437 (203) | 0/216 |
| UKOIL | M5 | 495 | 31.7 | -0.307 | -0.394 to -0.221 | 0/4 | -0.103 | -0.672 (203) | 0/216 |
| BTCUSD | H1 | 65 | 26.2 | -0.314 | -0.616 to -0.011 | 1/4 | -0.090 | -0.448 (26) | 27/177 |
| USDJPY | M15 | 102 | 28.4 | -0.315 | -0.520 to -0.109 | 1/4 | -0.134 | -0.021 (87) | 4/216 |
| GER40 | M1 | 213 | 32.9 | -0.320 | -0.467 to -0.174 | 0/4 | -0.101 | -0.526 (129) | 0/216 |
| UKOIL | M15 | 150 | 32.0 | -0.323 | -0.477 to -0.168 | 1/4 | -0.198 | -0.181 (68) | 7/216 |
| US30.F | M1 | 359 | 32.3 | -0.339 | -0.452 to -0.226 | 0/4 | -0.022 | -0.605 (136) | 0/216 |
| UKOIL | H1 | 88 | 22.7 | -0.363 | -0.606 to -0.119 | 0/4 | -0.299 | -0.093 (20) | 0/180 |
| EURUSD | M5 | 235 | 27.7 | -0.366 | -0.499 to -0.234 | 0/4 | -0.008 | -0.369 (170) | 0/216 |
| USOIL.S | M1 | 418 | 26.3 | -0.369 | -0.481 to -0.258 | 0/4 | +0.008 | -0.680 (170) | 0/216 |
| AUS200 | M1 | 270 | 28.5 | -0.407 | -0.579 to -0.235 | 0/4 | -0.035 | -0.729 (121) | 0/216 |
| BTCUSD | M1 | 309 | 29.1 | -0.418 | -0.535 to -0.301 | 0/4 | -0.035 | -0.684 (156) | 0/216 |
| COPPER | M15 | 98 | 24.5 | -0.436 | -0.637 to -0.234 | 0/4 | +0.151 | -0.491 (53) | 0/207 |
| USOIL | M5 | 204 | 24.0 | -0.456 | -0.595 to -0.317 | 0/4 | -0.088 | -0.499 (188) | 0/216 |
| HK50 | M1 | 362 | 22.4 | -0.458 | -0.574 to -0.343 | 0/4 | -0.050 | -0.683 (161) | 0/216 |
| XAGUSD | M1 | 327 | 27.2 | -0.467 | -0.573 to -0.360 | 0/4 | +0.064 | -0.624 (137) | 0/216 |
| UKOIL | M1 | 445 | 20.2 | -0.475 | -0.574 to -0.376 | 0/4 | +0.067 | -0.612 (146) | 0/216 |
| USOIL.S | H1 | 79 | 27.8 | -0.518 | -0.842 to -0.194 | 1/4 | -0.425 | -0.294 (18) | 4/180 |
| UK100 | M1 | 160 | 21.2 | -0.527 | -0.687 to -0.367 | 0/4 | -0.069 | -0.679 (114) | 0/216 |
| EURUSD | M1 | 283 | 20.8 | -0.609 | -0.708 to -0.510 | 0/4 | +0.002 | -0.782 (72) | 0/213 |
| PLATINUM | M15 | 276 | 19.9 | -0.620 | -0.705 to -0.534 | 0/4 | +0.045 | -0.720 (38) | 0/192 |
| USOIL | M1 | 341 | 14.4 | -0.646 | -0.746 to -0.545 | 0/4 | -0.003 | -0.852 (97) | 0/216 |
| USDJPY | M1 | 253 | 17.0 | -0.650 | -0.755 to -0.544 | 0/4 | +0.052 | -0.849 (84) | 0/216 |
| GBPUSD | M1 | 116 | 13.8 | -0.692 | -0.857 to -0.526 | 0/4 | -0.044 | -0.774 (74) | 0/201 |
| COPPER | M5 | 213 | 14.1 | -0.733 | -0.822 to -0.644 | 0/4 | -0.020 | -0.914 (44) | 0/189 |
| COPPER | M1 | 128 | 10.9 | -0.850 | -0.946 to -0.754 | 0/4 | +0.006 | -1.044 (4) | 0/75 |
| PLATINUM | M5 | 48 | 6.2 | -0.854 | -1.024 to -0.684 | 0/4 | -0.082 | -1.003 (13) | 0/150 |

## 2. Blues Chaser with the bands choosing the direction

Gold M1, dollars per trade at 0.01 lot, one trade at a time, same four untouched windows.

| Direction rule | Exit | Trades | Win % | $ per trade | 95% CI | Before costs | Windows + |
|---|---|---|---|---|---|---|---|
| random (now) | current: 0.5 target, 5 stop | 14677 | 78.4 | -0.744 | -0.783 to -0.706 | -0.055 | 0/4 |
| random (now) | best target/stop picked per window | 1902 | 41.5 | -0.521 | -0.928 to -0.114 | +0.455 | 1/4 |
| always in, toward the middle band | current: 0.5 target, 5 stop | 14982 | 79.3 | -0.694 | -0.732 to -0.656 | -0.042 | 0/4 |
| always in, toward the middle band | best target/stop picked per window | 6107 | 67.0 | -0.735 | -0.848 to -0.621 | +0.047 | 0/4 |
| always in, away from the middle band | current: 0.5 target, 5 stop | 14530 | 78.4 | -0.745 | -0.784 to -0.707 | -0.063 | 0/4 |
| always in, away from the middle band | best target/stop picked per window | 8693 | 74.3 | -0.785 | -0.860 to -0.711 | -0.098 | 0/4 |
| only beyond 2 sigma, snapback | current: 0.5 target, 5 stop | 3856 | 78.3 | -0.750 | -0.825 to -0.674 | -0.036 | 0/4 |
| only beyond 2 sigma, snapback | best target/stop picked per window | 3035 | 70.9 | -0.662 | -0.810 to -0.514 | +0.061 | 0/4 |
| only beyond 2.5 sigma, snapback | current: 0.5 target, 5 stop | 1472 | 78.8 | -0.715 | -0.835 to -0.594 | -0.011 | 0/4 |
| only beyond 2.5 sigma, snapback | best target/stop picked per window | 1000 | 60.9 | -0.653 | -1.066 to -0.240 | +0.115 | 0/4 |
| only beyond 3 sigma, snapback | current: 0.5 target, 5 stop | 386 | 78.0 | -0.775 | -1.015 to -0.535 | -0.077 | 0/4 |
| only beyond 3 sigma, snapback | best target/stop picked per window | 306 | 55.9 | -0.705 | -1.683 to +0.273 | -0.474 | 0/4 |
| only beyond 3 sigma, snapback, flat market | current: 0.5 target, 5 stop | 150 | 76.7 | -0.846 | -1.238 to -0.454 | -0.228 | 0/4 |
| only beyond 3 sigma, snapback, flat market | best target/stop picked per window | 131 | 57.3 | -1.235 | -2.349 to -0.121 | -0.383 | 0/4 |
| only beyond 3 sigma, snapback, calm market | current: 0.5 target, 5 stop | 296 | 79.7 | -0.676 | -0.942 to -0.409 | +0.097 | 0/4 |
| only beyond 3 sigma, snapback, calm market | best target/stop picked per window | 231 | 55.4 | -0.889 | -2.045 to +0.266 | -0.320 | 0/4 |
| only beyond 3 sigma, random direction | current: 0.5 target, 5 stop | 384 | 75.5 | -0.899 | -1.147 to -0.652 | -0.246 | 0/4 |
| only beyond 3 sigma, random direction | best target/stop picked per window | 339 | 70.2 | -0.363 | -1.101 to +0.375 | +0.311 | 1/4 |

With Blues Chaser's own exits every rule lost $0.68 to $0.90 a trade, about the same as random. Before costs they are all near zero: the bands do not predict which way gold goes next, so the loss is simply the spread and slippage.

## 3. Paper test

`scalpforge/blues_paper.py` runs two pretend R500 accounts at the same moments (M1 close beyond 2.5 sigma): one bets on the snapback, one flips a coin. Target $0.50, stop $5, 0.01 lot, live spread plus $0.27 slippage. A stop costs about R94, so going by the backtest R500 lasts about 30 trades, roughly a day. A blown account is counted and restarts at R500. The verdict needs 200 trades per account.
