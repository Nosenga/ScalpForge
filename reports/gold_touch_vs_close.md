# Gold breakout: enter on touch vs wait for the candle to close (2026-12-14)

Strategy: donchian_break XAUUSD M5 with the live settings (stop 2.5 x ATR, target 2 x stop, spread at most 10% of
the stop, 3-hour time exit). Simulated on HFM demo **M1** candles with the real per-minute spread,
2026-09-04 to 2026-12-11 (all the M1 history MT5 gives). Older part to 2026-11-12, newer part after.
Script: `reports/scripts/touch_vs_close.py`.

- **Wait for close (live):** the M5 candle closes beyond the prior 20-candle high/low, enter at the next open.
- **Enter on touch:** the moment the price breaks that level inside the candle, fill at the level (or the open if it
  gapped), using the previous candle's ATR, trend and EMA50 (nothing from the future).
  *Worst case* = the fill minute can hit your stop but not your target; *best case* = exits start the next minute.

| Version | Trades | Win % | Avg R | t | Total R | Older avg R | Newer avg R |
|---|---|---|---|---|---|---|---|
| Wait for close (live) | 415 | 39.5 | 0.000 | 0.00 | -0.1 | -0.069 | +0.158 |
| Enter on touch, worst case | 499 | 40.7 | +0.057 | 1.04 | +28.4 | +0.009 | +0.176 |
| Enter on touch, best case | 499 | 40.9 | +0.063 | 1.14 | +31.4 | +0.009 | +0.197 |
| Touch, worst case, $0.20 slippage | 499 | 40.1 | +0.048 | 0.87 | +23.9 | -0.003 | +0.176 |
| Touch, worst case, $0.50 slippage | 499 | 39.1 | +0.015 | 0.28 | +7.6 | -0.041 | +0.155 |
| Wait for close, $0.20 slippage | 416 | 39.4 | -0.004 | -0.06 | -1.5 | -0.071 | +0.154 |

1.5x spread changes little (gold's spread is about 3% of this stop): touch worst case +0.046R, close -0.003R.

## Verdict

Entering on the touch did better than waiting for the close in both periods, by about +0.06R per trade before
slippage. But no result is strong enough to rule out luck (|t| about 1 or less, need 2+), most of the profit is from the
last month's gold trend, and the gap shrinks to +0.02R if breakout fills slip by $0.50, which is common when gold
spikes. Not a reason to change the live bot yet.
