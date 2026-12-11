# ScalpForge

A local scalping bot for MetaTrader 5, sibling of TradeForge and CryptoForge.
No login, no cloud: run it on the PC where MT5 is open, it connects, and it
trades on its own on a **demo** account while you watch a dashboard at
`http://127.0.0.1:8765`.

Free tools only: Python, the official `MetaTrader5` package, pandas/numpy, and
the standard library web server. The look is TradeForge's theme
(`static/tradeforge-theme.css`).

## Read this first: the backtest found no edge

Before any demo trading, every strategy was tested on HFM demo history with
the broker's real per-candle spread, tuned on the older 70% and judged only on
the newest 30% (`reports/backtest.md`, regenerate with
`python -m scalpforge.research`).

Result of the run on 2026-12-11: **0 of 50 strategy/symbol/timeframe
combinations passed** (100+ held-out trades, average R > 0, t >= 2, still
positive with 1.5x spread).

- Forex on M1/M5 loses badly: EURUSD, GBPUSD and USDJPY lose 0.3 to 0.5R per
  trade even after tuning. On EURUSD M1 the median spread (1.6 pips) is larger
  than the median candle range (ATR 1.1 pips), so the cost eats everything.
- Gold (XAUUSD) is the only market near breakeven: about +0.00R per trade over
  4,104 held-out trades. That is no edge, just a cheaper spread relative to
  its moves.
- With zero spread, the strategies average about 0R. So a raw-spread account
  would cut the loss but not create a profit: there is no edge before costs to
  protect.
- Tuning mostly "worked" by picking strict spread filters that leave too few
  trades to mean anything, which is the same overfitting seen in TradeForge.

So ScalpForge ships in **watch-only mode** with **no strategies enabled**.
Turning a strategy on, even on demo, is a forward test of something that did
not pass, and the dashboard labels it "not proven".

## Safety layer (`scalpforge/risk_guard.py`)

Every order passes these checks first, and is refused otherwise:

1. **Kill switch** off (the red button on the dashboard; it also closes every
   ScalpForge position).
2. **TRADING_ENABLED=true** in `.env` (default false = watch only).
3. **DEMO account only.** There is no setting for real accounts; that needs a
   code change.
4. Symbol on `ALLOWED_SYMBOLS`.
5. **Stop loss required**, on the right side of the price.
6. **Lot <= MAX_LOT** (default 0.01).
7. **Max open positions** (default 2), one per symbol.
8. **Daily loss stop** (default 2% from the 00:00 UTC balance, open trades
   included): turns the kill switch on and closes everything.
9. **Spread filter**: spread at most `MAX_SPREAD_SL_FRACTION` (25%) of the
   stop, plus optional per-symbol caps in points.

The bot only touches positions with its magic number (880088), so your manual
trades and TradeForge's (770077) are left alone.

## Run it

MT5 must be open and logged in to the demo account, with **Tools > Options >
Expert Advisors > Allow algorithmic trading** ticked (only needed once trading
is on).

```powershell
cd C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge
```

First time only:

```powershell
py -3.14 -m venv .venv
```

```powershell
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

```powershell
Copy-Item .env.example .env
```

Start the dashboard and bot (opens your browser):

```powershell
.venv\Scripts\python.exe -m scalpforge
```

Re-run the backtest (about 1 minute; `--refresh` downloads fresh candles):

```powershell
.venv\Scripts\python.exe -m scalpforge.research --refresh
```

Run the tests:

```powershell
.venv\Scripts\python.exe -m pytest -q
```

### Turning a strategy on (demo forward test)

In `.env`, add jobs as `strategy:SYMBOL:TF` and, only if you want orders sent,
set `TRADING_ENABLED=true`. Each job uses the parameters the backtest picked
for it. The least bad on the last run were gold breakouts:

```
STRATEGIES=donchian_break:XAUUSD:M5,donchian_break:XAUUSD:M1
TRADING_ENABLED=true
```

Leave `TRADING_ENABLED=false` first for a day to see the signals it would
take in the Activity panel.

## Strategies (`scalpforge/strategies.py`)

| Name | Idea |
|---|---|
| `ema_pullback` | EMA 9 > 21 > 50, candle dips to EMA21 and closes back in trend |
| `bb_revert` | Close outside Bollinger(20,2) with RSI7 extreme in a flat market, target the middle band |
| `donchian_break` | Close beyond the 20-candle high/low while ATR is above its median |
| `rsi2_trend` | With the EMA200 trend, buy RSI2 < 10, sell RSI2 > 90 |
| `london_orb` | Break of the 06:00 UTC hour's range between 07:00 and 10:00, once a day |

Stops are ATR-based, targets a multiple of the stop. Trades still open after
60 candles (M1) or 36 candles (M5) are closed, as in the backtest. The same
code drives the backtest and the live bot.

## Files

```
scalpforge/
  config.py       .env settings, kill switch file
  risk_guard.py   the hard safety rules (pure Python, tested)
  mt5_link.py     MT5 connection, candles, orders, close-all
  strategies.py   the five scalping strategies
  backtest.py     candle backtester with real bid/ask spread
  research.py     held-out tuning and report
  bot.py          the trading loop
  server.py       local dashboard (127.0.0.1 only)
static/           dashboard page and TradeForge theme
reports/          backtest.md, backtest.csv, candidates.json
state/            kill switch, event log, candle cache (not in git)
tests/            safety layer and backtester tests
```

## Git

Run these yourself from the ScalpForge folder:

```powershell
git init
```

```powershell
git add .
```

```powershell
git commit -m "ScalpForge: local MT5 scalping bot with safety layer, held-out backtest and dashboard"
```

`.env` and `state/` are ignored. No GitHub repo has been created.
