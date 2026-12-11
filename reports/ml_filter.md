# ScalpForge ML filter (held-out, real spread)

Generated 2026-12-11T20:14:40+00:00 in 0.3 min by `python -m scalpforge.ml_filter`. No orders were placed.

A gradient-boosted classifier (scikit-learn) scores each strategy signal on XAUUSD and BTCUSD M5 and the bot skips low scores. Train = oldest 50% of each history, validation = next 20% (threshold chosen here), test = newest 30%, used once. Trades that overlap a boundary are dropped (embargo). Both bots go through the live spread rule (spread <= 25% of the stop).

## Verdict: DID NOT PASS

The filter did not clear every bar on held-out data. ML_FILTER=true alone is ignored; the bot uses this model only as a deliberate demo experiment with ML_FILTER_EXPERIMENT=true.

- Prediction quality (AUC, 0.5 = coin flip): train 0.645, validation 0.607, **test 0.559**
- Signals: train 23648, validation 8919, test 14604
- Threshold keeps about 15% of signals
- Random filters skipping the same share: median -125.8R, 95th percentile -54.5R; the model beat **98%** of them

## Held-out test, both symbols

| Bot | Trades | Win % | Total R | Avg R | t | Max DD R |
|---|---|---|---|---|---|---|
| Plain (no filter) | 5556 | 37.3 | -438.8 | -0.079 | -4.86 | 450.9 |
| With ML filter | 1196 | 39.0 | -39.6 | -0.033 | -0.95 | 62.3 |
| Plain, 1.5x spread | 5598 | 35.4 | -706.2 | -0.126 | -7.88 | 717.1 |
| ML, 1.5x spread | 1198 | 38.1 | -67.1 | -0.056 | -1.62 | 76.4 |

## Per symbol (held-out)

| Symbol | Test period | Plain trades | Plain avg R | ML trades | ML avg R | ML t |
|---|---|---|---|---|---|---|
| XAUUSD | 2026-07-14 to 2026-12-11 | 3484 | -0.024 | 967 | +0.001 | 0.03 |
| BTCUSD | 2026-08-30 to 2026-12-11 | 2072 | -0.172 | 229 | -0.179 | -2.37 |

Pass bar: 100+ test trades, average R > 0, t >= 2, more total R than the plain bot, better than 95% of random filters, and still positive with 1.5x spread.
