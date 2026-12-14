# Gold liquidity sweep / false-break reversal (2026-12-14)

Rule: the candle pokes past the highest high (or lowest low) of the last N candles, then **closes back inside**:
fade it at the next open (sell a swept high, buy a swept low). Stop just beyond the sweep's extreme (+0.25 x ATR,
at least 0.5 x ATR), target RR x stop, time exit after 3 h (M5) / 4 h (M15). Spread must be at most 20% of the stop.
Variants: N 10/20/50, RR 1/1.5/2, with or without an EMA200 trend filter, all hours or London/NY = 36 per timeframe.

HFM demo XAUUSD with the real per-candle spread. Tuned on 2025-07-21 to 2026-07-14, judged on 2026-07-14 to
2026-12-11. M15 is built from the M5 candles. Scripts: `reports/scripts/sweep_reversal*.py`.

| Version | Test trades | Win % | Avg R | t | 1.5x spread |
|---|---|---|---|---|---|
| Sweep M5, plain (N20, RR 1.5, no filter) | 2,278 | 35.8 | **-0.111** | -4.43 | -0.146 |
| Sweep M5, best on tuning (N50, RR 2, with trend, London/NY) | 136 | 33.1 | -0.014 | -0.12 | -0.066 |
| Sweep M15, plain | 770 | 34.9 | **-0.148** | -3.54 | -0.167 |
| Sweep M15, best on tuning (N10, RR 1.5, with trend, London/NY) | 257 | 40.1 | -0.019 | -0.26 | -0.028 |
| *Breakout, wait for close (donchian_break M5, same test period)* | 589 | 41.8 | +0.027 | 0.56 | +0.020 |
| *Breakout, enter on break (1-minute sim, Sep to Dec)* | 499 | 40.7 | +0.057 | 1.04 | +0.046 |

Variants positive on the test period: 0 of 36 on M5, 2 of 36 on M15 (about what chance gives).
1-minute check, Sep to Dec 2026: plain M5 sweep -0.091R (1,825 trades, t -3.2), best M5 -0.011R (91 trades).

## Verdict

Fading false breaks loses on gold. The plain version loses clearly (t below -3, not luck), and the best tuned
versions only reach break-even on unseen data. That fits the breakout results: on gold, breaks of recent highs/lows
tended to continue slightly more often than reverse. Not worth a demo slot.
