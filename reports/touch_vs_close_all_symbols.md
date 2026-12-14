# Breakout entries on every ScalpForge symbol: wait for close vs enter on break (2026-12-14)

donchian_break on M5 with each symbol's own tuned settings from `reports/backtest.csv`, simulated on HFM demo
**1-minute** candles with the real per-minute spread (all the M1 history MT5 gives: about 3 months, BTC about 2).
Enter on break uses the worst-case fill order (the fill minute can stop you out but not pay the target).
Older = first 70% of the period, newer = last 30%. Slippage stress = every entry 5% of the stop worse.
Script: `reports/scripts/touch_all_symbols.py`.

| Symbol | Settings | Version | Trades | Win % | Avg R | t | Total R | Older | Newer | With slippage |
|---|---|---|---|---|---|---|---|---|---|---|
| XAUUSD | SL 2.5xATR, RR 2, all hours | Wait for close | 415 | 39.5 | 0.000 | 0.00 | -0.1 | -0.069 | +0.158 | -0.044 |
| | | Enter on break | 499 | 40.7 | **+0.057** | 1.04 | +28.4 | +0.009 | +0.176 | +0.008 |
| USDJPY | SL 2.5xATR, RR 1.5, all hours | Wait for close | 45 | 44.4 | -0.035 | -0.25 | -1.6 | -0.005 | -0.671 (2) | -0.124 |
| | | Enter on break | 47 | 46.8 | +0.071 | 0.47 | +3.3 | +0.081 | -0.149 (2) | -0.023 |
| EURUSD | SL 2.5xATR, RR 2, all hours | Wait for close | 281 | 32.7 | -0.195 | -2.85 | -54.8 | -0.199 | -0.187 | -0.230 |
| | | Enter on break | 324 | 34.9 | -0.116 | -1.76 | -37.6 | -0.102 | -0.140 | -0.186 |
| GBPUSD | SL 2.5xATR, RR 2, London/NY | Wait for close | 281 | 29.9 | -0.259 | -3.93 | -72.7 | -0.229 | -0.316 | -0.302 |
| | | Enter on break | 305 | 34.1 | -0.156 | -2.41 | -47.5 | -0.099 | -0.266 | -0.236 |
| BTCUSD | SL 1.0xATR, RR 2, London/NY | Wait for close | 135 | 29.6 | -0.135 | -1.16 | -18.3 | -0.129 | -0.143 | -0.150 |
| | | Enter on break | 187 | 24.1 | -0.283 | -3.02 | -52.9 | -0.211 | -0.355 | -0.331 |

## Verdict

- **Gold is the only symbol where either version is above zero with enough trades.** Enter on break +0.057R per
  trade vs 0.000R, but t is about 1 (needs 2+) and most of it is from the last month's rally. Still not proven.
- **EURUSD and GBPUSD lose clearly with both versions** (t below -2). Entering early loses less, but still loses.
- **USDJPY** looks slightly positive on break, but 47 trades in 3 months is far too few to mean anything.
- **BTCUSD is worse on break**: its stop is only 1x ATR, so fake breakouts stop it out, and its spread is large.
- Entering on the break beat waiting in 4 of 5 symbols, so earlier entry seems to help breakouts in general, but it
  only turns a loser into a winner on gold. Keep the live demo to gold.
