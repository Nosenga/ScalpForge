# BTCUSD M5: fixed pip targets and daily trade limits (2026-12-12)

Data: HFM demo BTCUSD M5, 2026-01-01 to 2026-12-11 (99,000 candles), real per-candle spread.
Tuned on the oldest 70%, judged on the newest 30% (2026-08-30 to 2026-12-11). 1 pip = $1.
Same rules as the live bot: max hold 36 candles (3 h), spread must be at most 20% of the stop,
and a pip target under 2x the spread is skipped. Full grid: `btc_pip_targets.csv`
(4 strategies x 3 stop sizes x 2 sessions x 10 pip targets x 6 daily caps = 1,440 runs).

## Live strategy: rsi2_trend, stop 1.0 x ATR, London/NY hours (held-out period)

Median stop $117, strategy's own target $235, median spread $39.

| Take profit | Trades | Win % | Avg R | t | Total R |
|---|---|---|---|---|---|
| 0 (strategy's own exit, about 2x stop) | 116 | 37.9 | +0.057 | 0.44 | +6.6 |
| 25-75 pips | 0 | - | - | - | below 2x spread, all skipped |
| 100 | 137 | 65.7 | -0.089 | -1.57 | -12.2 |
| 150 | 134 | 60.4 | -0.043 | -0.63 | -5.8 |
| 200 | 129 | 55.0 | -0.025 | -0.31 | -3.2 |
| 300 | 123 | 43.9 | -0.069 | -0.71 | -8.5 |
| 400 | 120 | 39.2 | -0.044 | -0.39 | -5.2 |
| 600 | 114 | 36.8 | +0.061 | 0.44 | +7.0 |

Small targets win more often but lose overall: the $39 spread eats a large share of a $100-200 target.
Nothing here is statistically different from zero (|t| < 2).

Daily trade caps: the strategy takes about one trade a day, so caps of 5+ never bind; a cap of 3 cut the
held-out result from +6.6R to +0.6R.

## Picked on the training data only

The 15 best settings on the older 70% (any strategy, stop, session, pip target, cap; 100+ trades) all lost
on the held-out 30% except one (+0.009R). Only 4% of all 1,440 runs were positive on the held-out period.

## Verdict

No pip target or daily cap beats the strategy's own exit on BTC. Keep take profit at 0.
