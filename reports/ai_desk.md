# AI Desk: honest backtest (2026-12-18)

Module: `strategies/ai_desk.py`. Tests: `tests/test_ai_desk.py` (19 tests). Backtest: `reports/scripts/ai_desk_backtest.py`.
Data: gold M5, 27 Jul 2025 to 18 Dec 2026 (99,000 candles).

Costs included:
- real spread (at least 0.34)
- 0.27 slippage on every market fill
- gap-aware stops
- shorts close at the ask
- 3-hour time exit, the same as the bot's M5 maximum hold
- RISK rules: spread no more than 25% of the stop, at most 3 losing trades a day, one position at a time

## What can and can't be backtested

| Agent | Backtested? |
|---|---|
| SCAN (close within 0.3 ATR of the Asia high or low, 03:00-11:00 New York) | yes |
| VET (M15 EMA20 slope) | yes |
| RISK (spread, 3 losses a day, one position) | yes |
| SIZE | only changes the $ amount, not the R result |
| CRAWLER + SOCIAL (news) | **no**: there is no free archive of timestamped headlines. Their value can only be measured forward, from `state/ai_desk_log.jsonl` |

## Results

| Test | Trades | Win % | Avg R | t | Note |
|---|---|---|---|---|---|
| As specified (mid-range stop, 3R, VET on) | 431 | 46.6 | **+0.05** | 1.06 | 4 of 6 windows positive, but one window gives +26R of the +21.5R total |
| Longs only | 235 | 43.4 | 0.00 | 0.0 | |
| Shorts only | 196 | 50.5 | +0.11 | 1.49 | the same "shorts carry it" pattern as the Asian-range test |
| SCAN alone (VET off) | 460 | 45.7 | +0.03 | 0.56 | VET adds about +0.02R |
| 72 variants (stop, R, VET, nearness, one trade a day) | | | mean -0.04 | | 28 of 72 positive; every ATR-stop variant loses |
| **Walk-forward** (best earlier variant, scored on the next window) | 262 | 46.2 | **+0.02** | 0.44 | **not distinguishable from zero** |

The RISK rules almost never block a trade here. Their job is to protect the account, not to add edge.

## Verdict

AI Desk does not have a proven edge. It is essentially the Asian-range breakout we are already paper-testing (`asia_range:XAUUSD:M5`), with an EMA filter that helps a little. The headline +0.05R is not significant. Walk-forward gives +0.02R.

**Account size problem.** The median stop is about $22 of gold. At 0.01 lot that is about R400, roughly 24% of a R1,650 account. In demo mode, SIZE therefore vetoes every trade at the default 3% maximum risk. Paper mode allows it (`AI_DESK_PAPER_MAX_RISK_PERCENT=100`) so the signal can still be measured, and the log shows the real risk % on every vote.

**Recommendation.** Run `AI_DESK_MODE=paper` for 2-3 months next to the Asian-range job. Then use the log to check whether the news vote (SOCIAL) actually removes losers. Don't use demo mode until then.

## Paper test setup (added 2026-12-18)

**Kill rule, written down before the test starts.** After 60 trading days of paper trading, a desk is switched off for good if its average is below +0.10R per trade or its t is below 1.5. No tuning. The AI Desk dashboard tab shows the rule and each desk's progress.

**Two desks run side by side.**
- *full*: all agents.
- *core*: SCAN + SIZE + RISK only. It always runs on paper.

If core does as well as full, the news and VET agents are dead weight.

**Headline dataset.** `state/ai_desk_headlines.jsonl` saves every new headline once, with:
- its keyword score
- gold's price when the headline was first seen
- the price 30 minutes later, and the move in $ and in ATR

**Daily summary.** Once a day, `state/ai_desk_log.jsonl` gets one `daily_summary` line per desk, covering the previous UTC day (written when the bot first runs on the new day). It holds candles, setups, trades taken, vetoes per agent, agent errors and paper average R.

**Stop size.** The $22 median stop is already the mid-range stop, which is the default. The tighter 1.5 ATR stop has a median of $7, but it loses in the backtest (-0.08R over 546 trades). Even $7 at 0.01 lot is about 7.6% of R1,650, so no stop fits the 3% demo limit on this account.

## BTC M5 (added 2026-12-18): same rules, real HFM spread (~$40-60), 7.7 slippage

| Test | Trades | Win % | Avg R | t |
|---|---|---|---|---|
| As specified | 376 | 35.9 | **-0.13** | -2.41 |
| Weekends only | 62 | 25.8 | -0.29 | -2.51 |
| 72 variants | | | mean -0.18 | 0 of 72 positive |
| Walk-forward | 160 | 33.8 | **-0.25** | -2.96 |

On BTC the setup clearly **loses**, and weekends are the worst. The median stop is about $513, roughly 5.6% of the account at 0.01 lot. BTC runs as its own paper desk (`AI_DESK_SYMBOLS=XAUUSD,BTCUSD`), with separate stats, kill-rule counter and headline file (`state/ai_desk_headlines_BTCUSD.jsonl`), so its results don't mix with gold's. BTC has its own news keywords: war and fear count as bearish for BTC, while they're bullish for gold, and ETF flows, hacks and regulation are included.
