# Early exits ("self-awareness") and a Myfxbook sentiment filter (2026-12-14)

## 1. Exit rules

All 5 strategies x 5 symbols (EURUSD, GBPUSD, USDJPY, XAUUSD, BTCUSD) on M5, each with its tuned settings from
`reports/backtest.csv`, managed minute by minute on HFM demo **1-minute** candles with the real spread
(about 3 months: Sep to Dec 11 2026; BTC Oct to Dec). Same entries for every rule; only the exit changes.
25 combinations, 2,028 trades. Older = first 70% of the period, newer = last 30%.
Script and full table: `reports/scripts/exit_rules.py`, `reports/exit_rules.csv`.

| Exit rule | Avg R, all trades | Win % | Better than current exit: older | newer | Mean change older / newer |
|---|---|---|---|---|---|
| Current exit (stop, target, 3 h time exit) | **-0.062** | 40.1 | | | |
| Stop to break-even at +1R | -0.060 | 37.0 | 15 of 25 | 3 of 24 | +0.049 / -0.026 |
| Stop to break-even at +0.5R | -0.070 | 25.3 | 14 of 25 | 5 of 24 | +0.044 / +0.012 |
| Trailing stop 1R behind the best price, after +1R | -0.063 | 49.6 | 14 of 25 | 4 of 24 | +0.050 / -0.035 |
| Close if a 1-minute candle closes at -0.5R | -0.069 | 29.2 | 12 of 25 | 11 of 24 | -0.056 / -0.013 |
| Close after 30 min if still losing | -0.057 | 24.9 | 17 of 25 | 7 of 24 | +0.038 / -0.025 |

Gold breakout (donchian_break XAUUSD M5): current exit +0.057R; every rule was lower (+0.039 to +0.058), and all of
them cut the strong last month (+0.36R down to +0.19 to +0.30R).

**Verdict: no rule beats the current exit.** Every rule changes the result by less than 0.01R per trade overall.
The ones that helped on the older data hurt on the newer data, which is what luck looks like. Cutting early mostly
turns trades that would have recovered into small losses, and break-even / trailing stops cut the winners that pay
for the losers. Win % goes up with a trailing stop but the average R does not.

## 2. Myfxbook retail sentiment

Not testable yet: Myfxbook's API only gives the current Community Outlook snapshot (`get-community-outlook`, 100 calls
a day free); there is no historical download, so it can't be backtested. The only way is to start recording snapshots
now and test after a few months of data. The AI notes in SignalForge explain signals after the fact; they contain no
information the strategies don't already use, so there is nothing to test there.
