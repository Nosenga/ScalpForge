# ScalpForge strategies on indices and commodities (2026-12-18)

All 6 strategies (incl. ma_cross) x 18 HFM demo symbols x M1/M5 = 216 runs, same method as `backtest.md`:
real per-candle spread, settings tuned on the older 70%, judged once on the newest 30% (M1 about Nov to Dec 2026,
M5 about Jul to Dec 2026). Symbols: USA100 (NAS100), USA30, USA500, GER40, HK50, UK100, JPN225, AUS200, index futures
US100.F, US30.F, US500.F, GER40.F, oil USOIL/UKOIL (futures) and USOIL.S (spot), XAGUSD, Copper, Platinum.
Full table: `backtest_indices.csv`. Script: `scripts/indices_research.py`.

**Candidates (100+ test trades, avg R > 0, t >= 2, still positive at 1.5x spread): 0 of 216.**
20 runs were positive with 100+ trades; with 216 tries, about that many look good by chance.

Best 10 with 100+ test trades:

| Strategy | Symbol | TF | Trades | Win % | Avg R | t | 1.5x spread |
|---|---|---|---|---|---|---|---|
| ma_cross | US500.F | M5 | 121 | 43.0 | +0.197 | 1.55 | +0.144 |
| ma_cross | GER40 | M5 | 356 | 49.4 | +0.119 | 1.97 | +0.109 |
| donchian_break | USA30 | M1 | 134 | 36.6 | +0.093 | 0.74 | +0.003 |
| ma_cross | US500.F | M1 | 129 | 41.1 | +0.089 | 0.76 | +0.010 |
| bb_revert | USA500 | M5 | 237 | 54.9 | +0.081 | 1.16 | +0.036 |
| bb_revert | JPN225 | M5 | 202 | 54.5 | +0.065 | 0.96 | +0.043 |
| donchian_break | JPN225 | M5 | 564 | 41.8 | +0.064 | 1.25 | +0.051 |
| bb_revert | USA100 | M1 | 218 | 52.8 | +0.064 | 0.92 | +0.044 |
| rsi2_trend | US30.F | M1 | 109 | 43.1 | +0.057 | 0.47 | +0.047 |
| donchian_break | AUS200 | M5 | 158 | 44.3 | +0.051 | 0.55 | +0.029 |

Closest: ma_cross on GER40 M5 (+0.12R, 356 trades, t 1.97, still +0.11R at 1.5x spread). Not proven, but the only
one near the bar; worth a watch-only forward test rather than demo orders.
Clear losers: Copper and Platinum (spread too large for scalping, about -0.75R), HK50, silver, US oil futures.
