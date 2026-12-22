# "Ultimate 5 minute scalping strategy": first 4-hour range, false break back inside (2026-12-22)

Script: `reports/scripts/range4h_test.py`. No orders placed, no live settings changed. Costs: real spread, slippage, swap.

**Rules:** the range is the high/low of the day's first 4-hour candle (New York time), used after it closes until the next one. On M5, a candle closes outside the range, then a later candle closes back inside: enter on that close against the break, stop at the extreme of the move outside, target 2R. Several trades a day, one at a time, 6-hour time exit.

**Start time:** "first 4-hour candle" depends on the chart, so four were tried: 17:00 NY (HFM's first 4h candle), 19:00 (00:00 UTC in winter), 23:00 (the candle the video seems to mark), 00:00. The walk-forward also tuned the stop buffer (0 / 0.1 ATR), target (1/2/3R) and a minimum stop (none / 0.5 ATR): 48 variants, picked on 2 windows and traded untouched on the next, 4 times.

## Result

**0 of 23 markets passed.** All together 13164 trades, -0.252R per trade. Before costs most are slightly negative: there is no edge for the costs to eat.

| Market | Walk-forward trades | Win % | Avg R | 95% CI | Windows + | Before costs | As shown, 17:00 | 19:00 | 23:00 | 00:00 |
|---|---|---|---|---|---|---|---|---|---|---|
| HK50 | 277 | 31.0 | -0.064 | -0.239 to +0.110 | 1/4 | +0.138 | +0.096 | -0.164 | -0.256 | -0.265 |
| GER40 | 559 | 39.0 | -0.118 | -0.215 to -0.021 | 0/4 | -0.057 | -0.328 | -0.227 | -0.104 | -0.098 |
| XAUUSD | 512 | 33.8 | -0.125 | -0.237 to -0.013 | 1/4 | -0.054 | -0.140 | -0.160 | -0.159 | -0.155 |
| JPN225 | 535 | 30.8 | -0.131 | -0.251 to -0.010 | 0/4 | +0.015 | -0.174 | -0.174 | -0.088 | -0.158 |
| USOIL.S | 579 | 32.3 | -0.137 | -0.238 to -0.037 | 0/4 | +0.078 | -0.201 | -0.190 | -0.150 | -0.115 |
| US100.F | 634 | 33.4 | -0.169 | -0.277 to -0.061 | 0/4 | -0.046 | -0.108 | -0.160 | -0.210 | -0.099 |
| USA30 | 662 | 36.1 | -0.177 | -0.266 to -0.088 | 0/4 | -0.040 | -0.262 | -0.208 | -0.174 | -0.229 |
| USA100 | 605 | 29.4 | -0.178 | -0.298 to -0.059 | 0/4 | -0.054 | -0.115 | -0.162 | -0.195 | -0.081 |
| UKOIL | 557 | 31.2 | -0.184 | -0.291 to -0.076 | 0/4 | +0.085 | -0.184 | -0.200 | -0.156 | -0.121 |
| USA500 | 691 | 36.5 | -0.207 | -0.289 to -0.124 | 0/4 | -0.069 | -0.219 | -0.294 | -0.252 | -0.224 |
| US30.F | 695 | 34.1 | -0.208 | -0.296 to -0.120 | 0/4 | -0.014 | -0.287 | -0.275 | -0.228 | -0.271 |
| GER40.F | 635 | 31.8 | -0.221 | -0.317 to -0.125 | 0/4 | -0.045 | -0.341 | -0.222 | -0.175 | -0.258 |
| UK100 | 560 | 33.8 | -0.223 | -0.317 to -0.130 | 1/4 | -0.007 | -0.222 | -0.246 | -0.155 | -0.163 |
| USOIL | 607 | 27.0 | -0.228 | -0.332 to -0.124 | 0/4 | +0.123 | -0.321 | -0.244 | -0.210 | -0.188 |
| US500.F | 708 | 33.8 | -0.259 | -0.338 to -0.180 | 0/4 | -0.110 | -0.257 | -0.343 | -0.313 | -0.276 |
| AUS200 | 650 | 29.5 | -0.287 | -0.383 to -0.191 | 0/4 | -0.037 | -0.309 | -0.391 | -0.311 | -0.277 |
| EURUSD | 547 | 29.3 | -0.311 | -0.403 to -0.219 | 0/4 | -0.011 | -0.394 | -0.308 | -0.354 | -0.442 |
| XAGUSD | 619 | 26.5 | -0.354 | -0.445 to -0.263 | 0/4 | -0.057 | -0.328 | -0.365 | -0.343 | -0.303 |
| BTCUSD | 637 | 27.2 | -0.371 | -0.456 to -0.286 | 0/4 | -0.017 | -0.334 | -0.273 | -0.315 | -0.369 |
| USDJPY | 568 | 23.6 | -0.378 | -0.472 to -0.283 | 0/4 | -0.074 | -0.383 | -0.353 | -0.337 | -0.362 |
| GBPUSD | 592 | 24.5 | -0.402 | -0.491 to -0.312 | 0/4 | -0.048 | -0.393 | -0.398 | -0.348 | -0.445 |
| COPPER | 393 | 18.1 | -0.594 | -0.674 to -0.515 | 0/4 | +0.047 | -0.573 | -0.672 | -0.627 | -0.594 |
| PLATINUM | 342 | 15.2 | -0.635 | -0.719 to -0.550 | 0/4 | -0.078 | -0.584 | -0.639 | -0.680 | -0.674 |

*As shown* = the video's rules, no tuning (target 2R, stop at the extreme), over the same test period. Markets positive by start time: 17:00 1, 19:00 0, 23:00 0, 00:00 0 of 23. The start time doesn't matter: every choice loses.

## Compared with earlier tests

- Gold false-break reversal (Dec 14): -0.11 to -0.15R. This strategy on gold: -0.125R walk-forward. Same idea, same result.
- NAS100 NY-open sweep (Dec 18): +0.12R over 80 trades, not proven, watch-only. This strategy on USA100: -0.178R. The NY-open version trades only one hour with a structure-shift confirmation; this one trades the break all day.
- SMC sniper (Dec 18): gold M5 -0.17R. SMC zones (Dec 21): gold M5 -0.19R.

## v2: with the video transcript's extra rules (2026-12-22)

Script: `reports/scripts/range4h_v2.py`. Added: skip when the candle that comes back inside is bigger than half the range; when the stop at the extreme is over 2 or 3 ATR use the previous candle's wick (the video gives no cutoff: ours); the range is used only until the day ends (17:00 NY) or until the next range. EURAUD added (cost: EURUSD's spread factor and slippage, no swap). 144 variants per market.

**0 of 24 markets passed.** All together 12763 trades, win 28.4%, -0.261R per trade (v1: -0.252R). *As shown* below = 3 ATR wick cutoff, big-candle skip, 2R, day end. Positive *as shown* by start time: 17:00 1, 19:00 0, 23:00 0, 00:00 0 of 24.

| Market | Walk-forward trades | Win % | Avg R | 95% CI | Before costs | v1 avg R | As shown 17:00 | 19:00 | 23:00 | 00:00 |
|---|---|---|---|---|---|---|---|---|---|---|
| HK50 | 277 | 30.3 | -0.056 | -0.236 to +0.123 | +0.140 | -0.064 | +0.142 | -0.290 | -0.356 | -0.342 |
| JPN225 | 509 | 30.5 | -0.093 | -0.224 to +0.038 | +0.093 | -0.131 | -0.238 | -0.239 | -0.244 | -0.250 |
| USA100 | 559 | 29.2 | -0.097 | -0.226 to +0.033 | +0.053 | -0.178 | -0.208 | -0.203 | -0.265 | -0.177 |
| UKOIL | 554 | 32.7 | -0.111 | -0.217 to -0.005 | +0.163 | -0.184 | -0.391 | -0.378 | -0.314 | -0.273 |
| GER40 | 591 | 32.0 | -0.138 | -0.252 to -0.024 | -0.073 | -0.118 | -0.421 | -0.252 | -0.121 | -0.081 |
| UK100 | 548 | 36.3 | -0.145 | -0.248 to -0.042 | +0.024 | -0.223 | -0.296 | -0.228 | -0.175 | -0.098 |
| GER40.F | 543 | 34.3 | -0.149 | -0.266 to -0.033 | +0.007 | -0.221 | -0.486 | -0.299 | -0.247 | -0.289 |
| US100.F | 562 | 27.8 | -0.152 | -0.278 to -0.025 | -0.019 | -0.169 | -0.210 | -0.217 | -0.315 | -0.208 |
| USOIL.S | 492 | 34.6 | -0.168 | -0.278 to -0.058 | +0.078 | -0.137 | -0.294 | -0.319 | -0.245 | -0.186 |
| XAUUSD | 550 | 28.4 | -0.198 | -0.314 to -0.082 | -0.068 | -0.125 | -0.172 | -0.206 | -0.168 | -0.226 |
| USA30 | 538 | 34.4 | -0.202 | -0.309 to -0.095 | -0.039 | -0.177 | -0.355 | -0.287 | -0.178 | -0.265 |
| US30.F | 563 | 25.0 | -0.257 | -0.374 to -0.140 | -0.044 | -0.208 | -0.363 | -0.372 | -0.245 | -0.360 |
| EURAUD | 577 | 25.8 | -0.275 | -0.378 to -0.173 | +0.061 | - | -0.405 | -0.455 | -0.471 | -0.502 |
| USOIL | 555 | 24.5 | -0.285 | -0.394 to -0.176 | +0.072 | -0.228 | -0.440 | -0.381 | -0.345 | -0.311 |
| AUS200 | 628 | 27.2 | -0.300 | -0.408 to -0.192 | +0.009 | -0.287 | -0.368 | -0.400 | -0.387 | -0.368 |
| US500.F | 619 | 31.5 | -0.316 | -0.406 to -0.226 | -0.135 | -0.259 | -0.355 | -0.408 | -0.409 | -0.388 |
| USA500 | 599 | 30.7 | -0.325 | -0.427 to -0.224 | -0.194 | -0.207 | -0.312 | -0.344 | -0.383 | -0.347 |
| USDJPY | 529 | 23.8 | -0.333 | -0.438 to -0.228 | -0.018 | -0.378 | -0.479 | -0.469 | -0.398 | -0.471 |
| BTCUSD | 659 | 30.0 | -0.344 | -0.429 to -0.260 | +0.016 | -0.371 | -0.419 | -0.402 | -0.442 | -0.462 |
| XAGUSD | 599 | 23.5 | -0.381 | -0.478 to -0.285 | -0.070 | -0.354 | -0.474 | -0.424 | -0.471 | -0.406 |
| EURUSD | 590 | 24.9 | -0.415 | -0.502 to -0.328 | -0.110 | -0.311 | -0.488 | -0.503 | -0.490 | -0.535 |
| GBPUSD | 511 | 20.4 | -0.450 | -0.551 to -0.348 | -0.154 | -0.402 | -0.489 | -0.519 | -0.450 | -0.512 |
| COPPER | 329 | 18.2 | -0.603 | -0.694 to -0.512 | +0.015 | -0.594 | -0.710 | -0.821 | -0.832 | -0.737 |
| PLATINUM | 282 | 16.7 | -0.638 | -0.725 to -0.551 | -0.041 | -0.635 | -0.800 | -0.782 | -0.841 | -0.834 |
