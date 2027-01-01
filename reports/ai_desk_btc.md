# AI Desk on Bitcoin, version 2 (2027-01-01)

Code: `strategies/btc_desk.py`. Tests: `tests/test_btc_desk.py`. Paper only. **Not proven.**

## Why the old desk lost

The same rules on nine years of Binance 5-minute candles (2018 to 2026), with HFM-sized costs:

| | Trades | Win % | Average |
|---|---|---|---|
| After costs | 2,680 | 36.2 | **-0.14R** (t -7.8), negative in all nine years |
| Without costs | 3,524 | 42.8 | +0.02R (about zero) |
| Weekends, after costs | 528 | 32.8 | -0.23R |

The setup has nothing to give before costs, and the spread takes the rest. Extra votes can't fix that.

## What the published research says each desk should do

- **Agents don't create an edge; the system around them matters.** In a six-month live record of two LLM fleets, neither
  showed a directional edge. Fixed stops and targets and numeric instructions helped; sizing that ignored volatility hurt
  ([arXiv 2609.05663](https://arxiv.org/pdf/2609.05663)). A live test of six LLMs found mostly poor returns and weak risk
  control ([arXiv 2512.10971](https://arxiv.org/abs/2512.10971v1)). So every agent here is a fixed rule.
- **SCAN:** trend following over several days, with volatility-based stops, is the best supported crypto idea
  ([Catching Crypto Trends](https://concretumgroup.com/catching-crypto-trends-a-tactical-approach-for-bitcoin-and-altcoins/)).
- **FLOW:** real order imbalance says something about the next 4 to 12 hours, but only by a few hundredths of a percent, so
  it's a filter and not a signal ([arXiv 2607.09426](https://arxiv.org/pdf/2607.09426)).
- **CROWD:** the evidence on funding is mixed; one small test found the usual "fade the crowd" reading backwards
  ([askrubyai](https://askrubyai.github.io/blog/posts/2026-02-14-funding-rate-contrarian)). So it was tested, not assumed.
- **CRAWLER / SOCIAL:** in one daily portfolio study the sentiment-only version was the weakest
  ([arXiv 2508.16378](https://arxiv.org/html/2508.16378v2)). Headlines can't be backtested here, so they don't vote on Bitcoin.

## How it was tested

The plan was written before any result was seen. Rules were chosen on 2018-2023, then 2024-2026 was opened as an exam.
Costs: 0.14% a round trip plus swap. 16 setups (1h and 4h; 20- and 55-bar breakout, pullback, failed breakout; two exits).

**Agents, trades they passed against trades they blocked (all 16 setups):**

| Agent | 2018-2023 | 2024-2026 | Kept |
|---|---|---|---|
| VET: daily trend | +0.07R vs -0.08R | 0.00R vs -0.15R | yes |
| RISK: no weekends | +0.06R vs -0.11R | -0.04R vs -0.17R | yes |
| CROWD: funding | -0.03R vs -0.22R | -0.06R vs -0.13R (no help on breakouts) | yes |
| FLOW: real volume | +0.03R vs -0.04R | -0.02R vs -0.11R | yes |
| Open interest rising | -0.01R vs -0.04R | -0.05R vs -0.09R | no, 8 of 16 |
| Volatility not extreme | 0.00R vs +0.08R | -0.07R vs -0.04R | no, hurts |

**The desk chosen on 2018-2023 (4h, 55-bar breakout, stop 2 ATR, target 3R):**

| | Trades | Win % | Average | t |
|---|---|---|---|---|
| 2018-2023 | 139 | 44.6 | +0.53R | 3.4 |
| **Exam 2024-2026** | 83 | 33.7 | **+0.21R** | **1.04** |
| Exam, without the four agents | 134 | 29.9 | +0.01R | 0.0 |
| Exam, higher costs (0.20%) | 83 | 33.7 | +0.18R | 0.9 |

**It missed the pass mark.** The plan asked for t 1.5 and beating 95% of random entries; it got 1.04 and 89%. By year:
2024 +0.17R, 2025 -0.01R, 2026 +0.44R.

**The day desk** (1h, 55-bar breakout, trailing exit, at most 24 hours) made +0.32R over 187 exam trades (t 2.25), and about
-0.05R without the agents. It was added after seeing the exam, so treat that number as optimistic.

## On paper

- Four desks: swing and day, each with a *core* twin without FLOW, CROWD, VET and the weekend rule.
- About 28 swing and 62 day trades a year. Most trades lose: the longest losing run in the exam was 6.
- Judged by trades: at 40 closed trades, an average at or below 0R means off. At 100 it needs t 1.5. No tuning.
- Trades are saved in `state/btc_desk.json`. If ScalpForge was off, the missed candles are replayed (up to 14 days).
- The live code was run over Feb-Nov 2026 and took the same 255 trades as the backtest, with the same results.
- Account size: stops are about $2,050 (4h) and $775 (1h) away now, so the smallest lot (0.01) would risk roughly 22% and 8%
  of R1,650. Real orders would need a much bigger account, which is one more reason this stays on paper.

`AI_DESK_BTC=old` brings the old desks back, `off` stops Bitcoin. Scripts and data steps: project files,
`research/ai-desk-btc`.
