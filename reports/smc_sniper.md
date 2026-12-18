# "SMC Sniper" (another AI's plan) tested on gold, full costs (2026-12-18)

**Rules tested, as the plan describes:**
- **Session windows:** London 03:00-05:00 and/or New York 09:30-11:00 (New York time; NY open = 16:30 SAST).
- **Liquidity pools:** unswept swing highs/lows from the last 50 candles, plus the previous day's high/low.
- **Sweep:** a candle wicks through a pool and closes back inside it.
- **Confirmation:** either an engulfing candle back into the range within 3 candles, or a change of character (CHoCH):
  a close beyond the extreme of the 5 candles before the sweep, within 6 candles.
- **Entry:** next candle open. **Stop:** beyond the sweep wick + 0.1 ATR.
- **Exits:** TP at the nearest opposing pool, TP at 3R, or a split (half at the pool, stop to entry, rest at 3R).
- **Filters:** first target must be at least 3x the total cost. Optional H4 trend alignment (EMA50 on H4).
- **Trades:** one per side per session per day, one open at a time.

**Costs:** real spread per candle, **0.27 slippage on every market fill** (entry and stop; measured on your account),
and swap for each night held (gold long -0.73/oz, x3 on Wednesday). NASDAQ 100 (USA100) for comparison: slippage 1.85,
long swap -5.64.

**Variants:** 36 combinations (2 confirmations x 3 session choices x trend on/off x 3 exits).

**Walk-forward:** the data is split into 6 equal time windows. In each window, the bot trades the variant that did
best on all the earlier windows (min 20 trades). Only those out-of-sample results count.

Script `sniper.py` + `run_all.py`. Full tables: `variants_*.csv`.

## Results

| Data | The plan as written (London+NY, no trend filter) | Best of 36 in hindsight | **Walk-forward (out of sample)** | Variants positive |
|---|---|---|---|---|
| Gold M5, Jul 2025-Dec 2026 | -0.08 to -0.22R a trade (150-200 trades) | engulf, NY only, H4 trend, 3R: +0.50R, 42 trades, t 1.6 | **-0.17R, 65 trades** | 10 / 36 |
| Gold M1, Sep-Dec 2026 | -0.05 to -0.6R | engulf, NY, 3R: +0.17R, 56 trades, t 0.7 | **-0.58R, 55 trades** | 3 / 36 |
| USA100 M5 (comparison) | -0.03 to -0.05R | CHoCH, NY, TP at pool: +0.11R, 127 trades (but -$454 after costs) | **-0.17R, 105 trades** | 5 / 36 |

**Is the best gold M5 version stable?** "Engulf, NY only, H4 trend, 3R", R per window, oldest to newest:
**+3.7, +14.9, +8.0, +0.9, -4.1, -2.3**. It made its money during the 2025-26 gold rally and has lost in the two most
recent windows (Jul-Dec 2026). That's the same pattern as every earlier gold result.

**Win rate:** the plan's target is 60-65% wins at 1:2 or 1:3. Real figures: 24-38% at 3R, 38-55% with the pool or split
exit. None reaches 60%.

## Compared with earlier tests

- Gold sweep / false-break reversal (Dec 14): -0.11 to -0.15R. The sniper as written: -0.08 to -0.22R. About the same.
- NAS100 NY-open sweep (ScalpForge audit, Dec 18): +0.12R, 3 of 4 windows, 80 trades. The sniper's closest version
  on USA100 (CHoCH, NY, pool exit) is +0.11R in hindsight, but -0.17R walk-forward.

## Verdict

**It doesn't pass.** The plan as written loses on gold after costs. The versions that look good only look good in
hindsight. When the rules are picked on past data and traded forward, gold M5 loses -0.17R a trade, gold M1 -0.58R and
NASDAQ -0.17R. Nothing was changed in ScalpForge: Blues Chaser and the live settings are untouched.
