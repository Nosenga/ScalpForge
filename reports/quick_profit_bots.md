# "Close the moment it's in profit" bots, tested (2026-12-14)

What the TikTok bots do: open a trade, close it the second it shows a small profit (+$0.50 / +$1), and never take a
losing close. Tested on ScalpForge's HFM demo **1-minute candles with the real spread**, Sep 2 to Dec 11 2026
(all the M1 history MT5 gives), 0.01 lot, a ~$90 account (about your R1,650 demo). Random entries averaged over 5 runs.
A "blow-up" = the open loss eats the whole account (broker stop-out); then a fresh $90 is assumed.
Script: `quick_profit_bots.py` (same folder).

## Gold (XAUUSD)

| Bot | Win % | Blow-ups in 3 months | Result after refilling each time | First blow-up |
|---|---|---|---|---|
| Random entry, no stop, close at +$0.50 | 98.8 | 15 | -$1,292 | within the first day |
| Random entry, no stop, close at +$1 | 98.9 | 9 | -$579 | within the first day |
| Donchian breakout entry, no stop, close at +$0.50 | 98.4 | 10 | -$894 | day 6 |
| Grid + martingale (double the lot every $3 against, close basket at +$0.50) | 99.85 | 45 | -$3,745 | within the first day |
| Grid + martingale, $6 spacing | 99.9 | 16 | +$1,975 (only after 16 refills) | within the first day |

The win rate really is ~99%, which is why the lives look convincing. But each win is $0.50 and each loss is the
whole account. A single gold move of $90-200 against an open trade (several a week lately) wipes it out.
Biggest open loss a no-stop trade reached: -$200 to -$380 on 0.01 lot. Longest a losing trade was held: 6 to 18 days.

## EURUSD, USDJPY (calmer)

No-stop "close at +$0.50" showed **100% wins and no blow-up** in these 3 months, but only 4-24 trades in total
(losers sat open for up to 11 days), profit $2-20, while the open loss reached -$45 to -$85 on a $90 account (one more
bad week = gone). Grid/martingale blew up 2-8 times on EURUSD (-$46 to -$667) and 2-3 times on USDJPY (ended +$185 to
+$364 only by refilling the account after each wipe-out; first wipe-out on day 6 to 26).

## With a real stop (2.5 x ATR) and a tiny take-profit, Donchian gold entries

| Take-profit | Win % | Win % needed to break even | Avg R per trade |
|---|---|---|---|
| 0.05R (a few dollars) | 93.4 | 95.2 | -0.018 (t -2.4) |
| 0.1R | 89.8 | 90.9 | -0.011 |
| 0.25R | 77.4 | 80.0 | -0.027 |
| 0.5R | 63.5 | 66.7 | -0.026 |
| 1R | 48.9 | 50.0 | -0.004 |
| 2R (live) | 39.0 | 33.3 | -0.007 |

Smaller targets raise the win % exactly as much as they raise the win % you need. The spread is paid on every trade,
so tiny targets are slightly worse. Same on EURUSD and USDJPY.

## Verdict

"100% wins" comes from removing the stop loss (or averaging down with a grid/martingale), not from better entries.
It turns many small wins into one account-sized loss. On gold it blew a $90 account in under a day in most runs.
Not worth adding to ScalpForge or SignalForge, even on demo, except as a demonstration.
Why the lives look good: the losing trades are still open (shown as "floating", not closed), demo or cent accounts,
and you only see the streak, not the wipe-out. Grid/martingale write-ups on MQL5 say the same.
