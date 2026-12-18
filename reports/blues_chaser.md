# Blues Chaser refinement tests (2026-12-18)

**Data:** HFM demo XAUUSD from ScalpForge's cache, with the real spread on each bar (0.34 almost all the time).
M1: Sep 9 to Dec 18 2026 (99,000 bars). M5: Jul 2025 to Dec 2026 (17 months).
**Rules:** 0.01 lot, one trade at a time (the risk guard allows one Blues trade per symbol). After each exit it re-enters
on the next bar. Buys fill at the ask and close at the bid. A stop fills at the bar open if price gaps through it.
**Held-out check:** every variant is scored on the first 70% of the data ("train") and then on the last 30%, which it
never saw ("test"). $ = dollars per trade at 0.01 lot (1.0 of gold price = $1).
Scripts: `blues_lab.py`, `grid.py`, `refine.py`. Full tables: `grid_M1.csv`, `grid_M5.csv`, `refine.csv`.

## Results

| Refinement | Test win % | Test $/trade | Verdict |
|---|---|---|---|
| Your current setup (random direction, target 0.5, stop 5, M1) | 84 | -0.37 | loses about one spread a trade |
| Direction from the candle (momentum or reversal), EMA trend, 20-bar momentum, RSI fade, trend pullback, Donchian | 46-92 | -0.17 to -0.69 | none better than random |
| Direction from the 1h or 4h trend | 85 | -0.33 | same as random |
| Targets and stops 0.5-10 / 2-20 (60 combinations per direction rule, M1 and M5) | 20-92 | about -0.2 to -0.5 | ratio moves win % only |
| Bigger target than stop (20 vs 10) with the 1h/4h trend | 32 | -0.09 to -0.58 | train looked slightly positive on M5, test lost |
| ATR-sized target and stop | 28-76 | -0.32 to -0.42 | no help |
| London+NY hours only / Asia hours only | 84 | -0.36 to -0.48 | no help |
| Breakeven stop at half the target | 62-75 | -0.34 to -0.44 | no help (an early run looked better, but that was a fill error, now fixed) |
| Time stop after 10 bars | 77-83 | -0.37 to -0.46 | no help |
| Spread filter | - | - | not testable: HFM gold spread is 0.34 on 99% of bars |

No variant was positive on the test data with any statistical weight (best t = +0.3, which is noise).

## Why

When entries have no edge, the win % depends only on where the target and stop sit, and the average result is
**minus the cost of trading, about one spread ($0.34 at 0.01 lot) on every trade**. That holds however the target and
stop are set. A filter can only help if it predicts direction. None of the eight direction rules did on unseen gold data,
on either M1 or M5. A basket of several trades at once just multiplies the same loss per trade. Averaging down
(grid/martingale) was tested on Dec 14 (`research/quick_profit_bots.md`): it blew a $90 account within a day.

Your live demo (Dec 14-18, from ScalpForge's log): 29 closed trades, 16 wins (55%), average win R7.07, average loss
R-30.59, total **R-284.58**. That's in line with the backtest.

## What actually reduces the loss

1. **Fewer trades.** The loss grows with the number of trades. The dashboard's "max trades per day" already limits this.
2. **Cheaper trading.** An HFM Zero-type account with a lower gold spread cuts the cost per trade. That makes it lose
   more slowly, but it doesn't make it profitable.
3. **Stop sized to the account.** The stop of 5 costs about R90 at 0.01 lot, about 5% of a R1,650 demo.

---

# Variant: only trade toward the nearest liquidity pool (2026-12-18 evening)

**Liquidity pools.** These are the levels where stops are likely to sit. A pool only counts once it is confirmed,
so the test never uses future data, and it is removed as soon as price trades through it (swept). Three kinds:
- **Swing highs/lows:** a high with 5 lower highs on each side (or a low with 5 higher lows).
- **Equal highs/lows:** two unswept swing points within 0.1 x ATR of each other. Usually called the strongest pools.
- **Previous day high/low.**

**Rule.** On every bar, find the nearest unswept pool above price and the nearest below. Trade toward the closer one,
but only when it is within a set distance (0.5, 1, 2 or 4 x ATR), since closer should mean more likely to be reached.
The entry can be at any time, as long as the trade points at that pool.

**Exits tested:**
- (a) Your Blues exit, aimed at the pool: 0.5 target / 5 stop on M1, 2 / 10 on M5.
- (b) Take profit at the pool (the sweep), with the stop at 0.5x, 1x or 2x the distance to the pool on the other side.

Same data and checks as above: real spread, gap-aware stops, judged on the newest 30% the rules never saw. 192
variants in total. Script `liquidity.py` + `liq_grid.py`, full table `liquidity_grid.csv`.

## First question: is the nearest pool really likely to be swept?

Before spread, we checked how often price reaches the nearest pool before moving the same distance the other way.
A real edge would show clearly more than 50%.

| Pools | M1 train | M1 test | M5 train | M5 test |
|---|---|---|---|---|
| All, within 1 ATR | 48% | 46% | 51% | 52% |
| Swing only, within 0.5 ATR | 43% | 42% | 47% | 46% |
| Equal highs/lows, within 1 ATR | 48% | 58% | 49% | 51% |

**So the nearest pool is a coin flip.** The very close pools (within 0.5 ATR) are actually reached *less* often than
a move the same distance away (42-47%). Price tends to bounce off a nearby swing level before it sweeps it. Equal
highs/lows hit 58% on the M1 test, but only 48% on the older data, so that's not a stable edge.

## Results with spread

| Version | Test trades | Test win % | Test $/trade |
|---|---|---|---|
| **Current Blues Chaser, M1 (random, 0.5/5)** | 12,679 | 84 | **-0.37** |
| Toward pool, Blues exit, M1 (all pools, within 1-4 ATR) | 4,000-11,300 | 83-84 | -0.38 to -0.42 |
| Toward pool, Blues exit, M1 (equal highs/lows) | 75-800 | 83-85 | -0.31 to -0.44 |
| TP at the pool, M1 (all/swing pools) | 1,400-7,500 | 15-63 | -0.27 to -0.40 |
| **Current Blues Chaser, M5 (random, 2/10)** | 9,504 | 80 | **-0.47** |
| Toward pool, Blues exit, M5 | 1,100-8,600 | 80-82 | -0.19 to -0.40 (train -0.43 to -0.69) |
| TP at the pool, M5 (all/swing pools) | 750-6,200 | 24-68 | -0.33 to +0.05 |
| Equal highs/lows or previous day high/low, either exit | 6-560 | - | some + on test, all - on train, t <= 1.4 |

No variant was positive on **both** the older 70% and the newest 30%. A few small groups (previous day high/low:
6-40 trades) look positive on the test part only, which is what chance produces among 192 tries.

## Verdict

Aiming Blues Chaser at the nearest liquidity pool does **not** improve it. Results stay at about minus one spread per
trade, the same as random entries. The idea fails at the first step: on gold, the nearest pool is not reached more often
than a move the same distance away.

---

# The other AI's five suggestions, checked and tested (2026-12-18, night)

Script `ai_ideas.py`, table `ai_ideas.csv`. Data and method as above (gold M1 + M5, plus NASDAQ 100 `USA100` M1 with
2.5/25 Blues settings). New in this round:
- **Gross result:** the result before spread and slippage, which shows whether any edge exists before costs.
- **Measured slippage:** from `reports/cost_model.json`, measured on your account: gold 0.27 per market fill,
  USA100 1.85. Blues Chaser closes with a market order, so it pays slippage on the way in and on the way out.

**Code check.** Several names it cited don't exist in ScalpForge: `RiskGuard`/`check_risk()` (it's the function
`risk_guard.check_order`), `StopOrder`, `check_entry()`, `TradeCostAnalyzer`. `busy_until` exists in
`scalpforge/backtest.py`, but that file backtests the candle strategies, not Blues Chaser.

| # | Suggestion | What we found | Test $/trade (gold M1) |
|---|---|---|---|
| - | Current design, as tested so far | gross (before costs) -0.02, so no edge at all | -0.37 |
| - | **Current + your real slippage (0.27)** | costs more than double | **-0.89** |
| 1 | Volatility / cost gate: trade only if ATR over 15 min >= 3, 5, 8 or 12x spread | fewer trades, same loss per trade; gross still ~0 | -0.36 to -0.45 |
| 2 | Backtest vs live basket mismatch | No mismatch: the Blues backtests already ran 1 trade at a time, the same as the live risk guard. A real basket of 5 just gives 5x the trades and 5x the loss | -0.35 (x5 trades) |
| 3 | Stop beyond the previous candles' wicks (1, 5, 15 candles), alone or combined with the fixed stop | gross ~0 in every version | -0.34 to -0.38 |
| 3b | "min(stop, open) gap logic is an error" | It isn't. When a bar opens past the stop, a real stop order fills at that worse open price, so the backtest is right to charge that | - |
| 4 | Circuit breaker: pause 1 hour after 1, 2 or 3 net losses in a row | fewer trades and less total loss, same loss per trade (your daily losing-trade limit already does this, more strictly) | -0.36 to -0.39 |
| 4b | Net-cost tracker (gross / spread / slippage / net per trade) | useful for monitoring, but it measures the loss rather than fixing it | - |
| 5 | Blues only in the New York open (09:30-11:00 NY), random direction | worse | -0.48 |
| 5b | NY-open sweep + break of structure entry, with or without VWAP side + rising volume | gold M1: 4 test trades; USA100 M1: -7.8 (Blues exit) / +176 on 7 trades (2R exit, train -28) | too few trades |

On gold M5 (17 months), the NY sweep entry with the Blues 2/10 exit was the only result positive on both parts:
+0.36 on 44 trades (train), +1.25 on 16 (test). It **fails** these checks:
- 60 trades in 17 months, t 1.2
- neighbouring settings lose (1/5: -0.50, 3/10: -0.03, 2/5: -0.10)
- with your measured slippage it's **-0.67 a trade**

So it's not an edge.

## Verdict

None of the five ideas improves Blues Chaser. The new finding: **real slippage makes it lose about 2.5 times more than
the earlier tests showed** (-$0.89 a trade on gold instead of -$0.37). The gross result before costs is about zero in
every version, so there is nothing for a cost gate, a circuit breaker or a better stop to protect.

---

# Three more ideas (2026-12-18, late)

## 1. Take-profit as a limit order + a lower-cost account (Blues, random direction, newest 30% of data)

Your account's cost per trade: spread 0.34, plus 0.27 slippage on each market fill. "Zero-type" is an **estimate** for a
raw-spread account: spread 0.12 + $0.06 commission per 0.01 lot round trip. I couldn't find HFM's exact gold figures;
check them on a Zero demo. Script `limit_tp.py`, table `limit_tp.csv`.

| Gold M1, target 0.5 / stop 5 | Win % | $/trade |
|---|---|---|
| Now (market exits) | 80 | **-0.89** |
| Take-profit as a limit order on MT5 | 80 | -0.67 |
| + Zero-type account | 84 | -0.51 |
| + Zero-type and slippage only 0.10 | 87 | -0.30 |
| Best case imaginable (spread 0.05, no slippage, $0.06 commission) | 90 | -0.13 |

The other targets and stops (1/5, 2/10 on M1; 2/10 and 5/10 on M5) give the same picture. Limit take-profits and a
cheaper account make it lose more slowly, but even the best case is negative.

## 3. Asian-range breakout on gold (with the break), see `research/smc_sniper/asia_break.py`

**Rules:**
- **Range:** the Asia high/low from 19:00 to 03:00 New York time (02:00-10:00 SAST).
- **Entry:** the first break between 03:00 and 11:00 or 14:00 NY, either on an M5 close or with a stop order.
  One trade a day.
- **Stop:** the other side of the range, the middle of the range, or 1.5 ATR.
- **Target:** 1, 2 or 3R. Time exit at 16:00 NY.
- **Filter (optional):** a range-width filter.

Gold M5, Jul 2025-Dec 2026, full costs. 72 variants, walk-forward over 6 windows.

| | Result |
|---|---|
| All 72 variants | 46 positive, average -0.08R (ATR stops lose badly) |
| Best: entry on close, stop at range middle, 3R, entries until 11:00 NY | +0.10R a trade, 303 trades, t 1.4. R per window: +4.4, -12.5, +2.7, +19.3, +11.5, +5.0 |
| All 24 "stop at range middle" variants | all positive (+0.03 to +0.10R) |
| **Walk-forward (picking from all 72)** | **-0.10R, 215 trades** |
| Best variant split by side | longs -0.03R (166 trades), shorts +0.26R (137 trades, t 2.2) |

**Verdict:** this doesn't pass the walk-forward test, but it's the most consistent family found on gold so far. All 24
mid-range-stop versions are positive, and 5 of 6 windows are positive. Two cautions:
- I picked the "mid-range stop" family after seeing the results.
- The gains come from short trades during a year when gold mostly rose, which is odd and may be luck.

It's worth a **watch-only (paper) forward test**, not real orders.

## 4. Tick data

MT5 ticks can only be exported on your PC. The new script `reports\scripts\export_ticks.py` (read-only, places no
orders) saves them. Run it from the ScalpForge folder with MT5 open:
`.venv\Scripts\python.exe reports\scripts\export_ticks.py 60`
It prints how many days HFM returned, and I'll then rerun the 0.5/5 tests tick by tick.
