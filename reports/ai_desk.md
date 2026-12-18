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
