# ScalpForge backtest (held-out, real spread)

Generated 2026-12-12 10:18 UTC in 0.9 min by `python -m scalpforge.research`. No orders were placed.

Method: MT5 bid candles with each candle's recorded spread. BUY fills at next open + spread, SELL exits on the ask. Stop first if a candle touches both levels; gaps fill at the open. Max hold 60 candles on M1, 36 on M5. Each history is split by time: variants (stop, reward:risk, spread filter, session) are picked on the older 70% and judged only on the newest 30%. **Stress** reruns the pick with spreads 1.5x wider. **Gross** reruns it with zero spread: the edge before any cost, which no account type can beat. **Default** is one fixed variant (SL 1.5xATR, RR 1.5, no filter, all hours) with no tuning at all.

How to read it: results in R (multiples of the amount risked). **t** is average R over its standard error; 10 combinations were tested, so a few will reach t 2 by luck alone. A **candidate** needs 100+ held-out trades, average R > 0, t >= 2, and a positive average under 1.5x spread.

## Summary

- Tuned picks on held-out data: 1247 trades, **-733.7R** (-0.588R per trade)
- Untuned default on held-out data: 4310 trades, **-2783.7R** (-0.646R per trade)
- Positive in both tuning and test with 30+ test trades: **0 of 10**
- Candidates (pass every bar above): **0** — nothing showed a reliable edge after costs

## By strategy (held-out)

| Strategy | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| ema_pullback | 647 | -406.4 | -0.628 | 1504 | -1031.4 | -0.686 |
| bb_revert | 170 | -94.4 | -0.555 | 420 | -263.8 | -0.628 |
| donchian_break | 183 | -88.0 | -0.481 | 1011 | -646.4 | -0.639 |
| rsi2_trend | 157 | -87.1 | -0.555 | 1298 | -775.1 | -0.597 |
| london_orb | 90 | -57.8 | -0.642 | 77 | -67.0 | -0.870 |

## By symbol (held-out)

| Symbol | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| ETHUSD | 1247 | -733.7 | -0.588 | 4310 | -2783.7 | -0.646 |

## By timeframe (held-out)

| Tf | Tuned trades | Tuned total R | Tuned avg R | Default trades | Default total R | Default avg R |
|---|---|---|---|---|---|---|
| M1 | 961 | -650.4 | -0.677 | 915 | -640.9 | -0.700 |
| M5 | 286 | -83.3 | -0.291 | 3395 | -2142.8 | -0.631 |

## Every combination (sorted by held-out avg R)

| Strategy | Symbol | TF | Picked on tuning | Tune avg R | Test period | Trades | Win % | PF | Total R | Avg R | t | Max DD R | Buy R / Sell R | Stress avg R | Gross avg R (no spread) | Default avg R | Med spread pts | Move % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ema_pullback | ETHUSD | M5 | SL 2.5xATR, RR 1.5, spr<=20%SL, london_ny | 0.111 | 2026-08-31 to 2026-12-12 | 47 | 44.7 | 0.92 | -1.7 | -0.037 | -0.24 | 7.1 | -0 / -1.7 | -0.137 | 0.15 | -0.675 | 4860 | -39.6 |
| rsi2_trend | ETHUSD | M5 | SL 2.5xATR, RR 2.0, spr<=20%SL, london_ny | -0.04 | 2026-08-31 to 2026-12-12 | 45 | 42.2 | 0.88 | -2.1 | -0.047 | -0.35 | 6.7 | -1 / -1.1 | -0.147 | 0.204 | -0.585 | 4860 | -39.6 |
| donchian_break | ETHUSD | M5 | SL 2.5xATR, RR 1.5, spr<=20%SL, all | -0.062 | 2026-08-31 to 2026-12-12 | 86 | 36 | 0.64 | -18 | -0.209 | -1.91 | 20 | -6.1 / -11.9 | -0.234 | 0.038 | -0.615 | 4860 | -39.6 |
| bb_revert | ETHUSD | M5 | SL 2.5xATR, RR 1.0, spr<=20%SL, london_ny | 0.051 | 2026-08-31 to 2026-12-12 | 20 | 40 | 0.45 | -5.7 | -0.285 | -1.61 | 7.6 | -4.7 / -1 | -0.321 | -0.057 | -0.597 | 4860 | -39.6 |
| bb_revert | ETHUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, london_ny | -0.655 | 2026-11-21 to 2026-12-12 | 150 | 19.3 | 0.26 | -88.7 | -0.591 | -8.59 | 89.7 | -40.9 / -47.8 | -0.854 | 0.044 | -0.757 | 4180 | -13.4 |
| london_orb | ETHUSD | M5 | SL 2.5xATR, RR 2.0, nofilter, all | -0.485 | 2026-08-31 to 2026-12-12 | 88 | 12.5 | 0.27 | -55.8 | -0.634 | -6.2 | 55.8 | -24.8 / -31 | -0.798 | -0.123 | -0.867 | 4860 | -39.6 |
| ema_pullback | ETHUSD | M1 | SL 2.5xATR, RR 1.0, nofilter, all | -0.737 | 2026-11-21 to 2026-12-12 | 600 | 16.2 | 0.19 | -404.7 | -0.674 | -22.69 | 404.7 | -189.6 / -215.1 | -0.897 | 0.059 | -0.731 | 4180 | -13.4 |
| donchian_break | ETHUSD | M1 | SL 1.0xATR, RR 2.0, nofilter, london_ny | -0.667 | 2026-11-21 to 2026-12-12 | 97 | 9.3 | 0.2 | -70 | -0.722 | -8.12 | 75 | -32 / -38 | -0.943 | 0.199 | -0.709 | 4180 | -13.4 |
| rsi2_trend | ETHUSD | M1 | SL 1.0xATR, RR 2.0, nofilter, all | -0.543 | 2026-11-21 to 2026-12-12 | 112 | 8 | 0.17 | -85 | -0.759 | -9.8 | 85 | -30 / -55 | -0.926 | 0.156 | -0.641 | 4180 | -13.4 |
| london_orb | ETHUSD | M1 | SL 1.5xATR, RR 1.5, nofilter, all | -1 | 2026-11-21 to 2026-12-12 | 2 | 0 | 0 | -2 | -1 | -1.25972e+14 | 2 | 0 / -2 | -1 | 0.25 | -1 | 4180 | -13.4 |
