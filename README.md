# ⚡ ScalpForge

**Part of the [TradeForge](https://github.com/Nosenga/TradeForge) family.** ScalpForge is a local scalping bot for MetaTrader 5. No login, no cloud: run it on the PC where MT5 is open, it connects, and it trades on its own on a **demo** account while you watch a dashboard at `http://127.0.0.1:8765`.

![TradeForge family](https://img.shields.io/badge/family-TradeForge-blueviolet)
![Status](https://img.shields.io/badge/status-watch--only-yellow)
![Python](https://img.shields.io/badge/python-3.14-blue)
![MT5](https://img.shields.io/badge/MetaTrader-5_demo-blue)
![License](https://img.shields.io/badge/license-private-red)

> ⚠️ **The backtest found no edge.** ScalpForge ships in watch-only mode with no strategies enabled. Demo accounts only: there is no setting for real money. Read [Backtest Results](#-backtest-results) before turning anything on.

---

## 📋 Table of Contents

- [The TradeForge Family](#-the-tradeforge-family)
- [What is ScalpForge?](#-what-is-scalpforge)
- [Features](#-features)
- [Tech Stack](#️-tech-stack)
- [Project Structure](#-project-structure)
- [Getting Started](#-getting-started)
- [Trading Strategies](#-trading-strategies)
- [Backtest Results](#-backtest-results)
- [ML Filter](#-ml-filter-tested-did-not-pass)
- [Trade Settings](#️-trade-settings-dashboard)
- [Telegram Alerts](#-telegram-alerts)
- [Security Notes](#-security-notes)

---

## 🧩 The TradeForge Family

ScalpForge is one of four projects in the **TradeForge** environment. Each lives in its own repo and runs on its own, but they share a look (the TradeForge theme), the same safety rule (paper, demo or testnet before any real money) and the same honesty rule (a win rate is only shown if a real backtest produced it). [TradeForge](https://github.com/Nosenga/TradeForge) is the umbrella platform and its README describes how they fit together.

| Project | Role | Markets | Stack | Local address | Status |
|---|---|---|---|---|---|
| [**TradeForge**](https://github.com/Nosenga/TradeForge) | Umbrella platform: bots, signals, backtesting, Learn | Forex, gold, BTC (MT5 or Twelve Data) | FastAPI + React + Supabase | API `:8001`, UI `:5173` | Paper and MT5 demo bots |
| [**SignalForge**](https://github.com/Nosenga/SignalForge) | Signals you copy into MetaTrader by hand | XAUUSD, EURUSD, USDJPY | FastAPI + SQLite | `:8000` | Live signals + Telegram alerts |
| [**ScalpForge**](https://github.com/Nosenga/ScalpForge) | Scalping bot for MT5 | Forex, gold, BTC (MT5 demo) | Python + MetaTrader5 | `:8765` | Watch-only: backtest found no edge |
| [**CryptoForge**](https://github.com/Nosenga/CryptoForge) | Binance Spot bot with exchange-side OCO | BTCUSDT, ETHUSDT | ASP.NET Core 8 + SQLite | `:5021` | Testnet validation, edge not proven |

📍 **You are here: ScalpForge.** Every project has its own port, so all four can run at once on one PC.

---

## 🧹 January 2027 overhaul

- **Markets:** gold (XAUUSD), NAS100 (USA100) and GER40 only. Other symbols stay in the backtest files for re-testing.
- **Demo trading list: empty.** No strategy has passed the held-out test with real costs, so nothing sends orders.
- **Watch-only (paper), all unproven:** `band_snap:XAUUSD:M15`, `ny_sweep:USA100:M5`, `london_orb:GER40:M5`, `ma_cross:GER40:M5`, `london_orb:XAUUSD:M5`, `donchian_touch:XAUUSD:M5`, `asia_range:XAUUSD:M5`, plus the gold evening drift (paper only).
- **Removed:** Blues Chaser (real and paper versions: no edge, it lost in every test and on demo) and every losing watch job. Recover them from git history.
- **AI Desk on Bitcoin (`strategies/btc_desk.py`, paper only, unproven):** 4-hour and 1-hour breakouts that must also pass real buying/selling volume, funding rate, the daily trend and a no-weekend rule. It uses free Binance data, fills at HFM prices and costs, survives restarts, and replays up to 14 days missed while ScalpForge was off. Results and limits: `reports/ai_desk_btc.md`. Setting: `AI_DESK_BTC=new|old|off`.
- **AI (`scalpforge/ai.py`, optional, advisory):** news sit-out around high-impact events (free calendar, no AI needed); an AI pre-trade opinion on each signal that is scored on paper ("AI said take" vs "AI said skip") and never blocks a trade; a daily plain-English journal at 21:00 South Africa time (`state/journal/`). Uses the free Groq key in `AI_DESK_LLM_KEY`; `SCALPFORGE_AI=off` turns it off. Stops, lots and limits can't be changed by the AI.
- **Cost guard:** `MAX_COST_SL_FRACTION` (default 0.10) refuses trades whose spread + slippage is over 10% of the stop. **Entry filters** Strict / Relaxed: Relaxed paper-trades what the filters skip.

## 🎯 What is ScalpForge?

TradeForge's bots work on 5-minute to daily candles. ScalpForge asks whether **M1 and M5 scalping** can work on the same MT5 demo account, and tests that honestly before trading.

It:

- **Connects** to the MT5 terminal on this PC: either the one you are already logged into, or it starts MT5 and logs in itself with `MT5_LOGIN`, `MT5_PASSWORD` and `MT5_SERVER` from `.env`
- **Scans** EURUSD, GBPUSD, USDJPY, XAUUSD and BTCUSD on M1 and M5
- **Backtests** five scalping strategies with the broker's real per-candle spread, tuned on old data and judged on new data
- **Trades** only on a demo account, only when you switch it on, and only through a hard safety layer
- **Alerts** you on Telegram through SignalForge's bot
- **Shows** everything on a local dashboard in the TradeForge theme (`static/tradeforge-theme.css`)

---

## ✨ Features

### 🛡️ Safety layer (`scalpforge/risk_guard.py`)

Every order passes these checks first, and is refused otherwise:

1. **Kill switch** off (the red button on the dashboard; it also closes every ScalpForge position).
2. **TRADING_ENABLED=true** in `.env` (default false = watch only).
3. **DEMO account only.** There is no setting for real accounts; that needs a code change.
4. Symbol on `ALLOWED_SYMBOLS`.
5. **Stop loss required**, on the right side of the price.
6. **Lot <= MAX_LOT** (default 0.01).
7. **Max open positions** (default 2), one per symbol.
8. **Daily loss stop** (default 2% from the 00:00 UTC balance, open trades included): turns the kill switch on and closes everything.
   - Optional **losing-trade limit** (`MAX_LOSING_TRADES_DAY`, off by default): after N trades closed at a loss in a UTC day, no new trades until 00:00 UTC; nothing is closed. Open trades count toward it, so a day can't end with more than N full losses. Meant for small demo accounts where one minimum-lot trade is a big share of the balance; keep `MAX_DAILY_LOSS_PERCENT` as a wider backstop.
9. **Spread filter**: spread at most `MAX_SPREAD_SL_FRACTION` (25%) of the stop, plus optional per-symbol caps in points.

The bot only touches positions with its magic number (880088), so your manual trades and TradeForge's (770077) are left alone.

### 🖥️ Dashboard
- Local only (`127.0.0.1:8765`), opens in your browser on start
- Activity panel shows the signals it would take, even in watch-only mode
- Kill switch, Telegram test button, and a "not proven" label on any strategy you turn on
- **Strategies** panel: tick which strategy runs on which symbol and timeframe, with each one's backtest score and best fit
- **Trade settings** panel: take profit in pips, lot size, lot cap, max open trades and max trades per day, saved in `state/controls.json` (see below)

### 🧪 Research
- Held-out backtester and report (`python -m scalpforge.research`)
- ML signal filter with its own held-out test (`python -m scalpforge.ml_filter`)
- Tests for the safety layer and the backtester

---

## 🛠️ Tech Stack

Free tools only.

| Technology | Purpose |
|------------|---------|
| **Python 3.14** | Core language |
| **MetaTrader5** | Official package: candles, spreads and demo orders from the MT5 terminal (Windows) |
| **pandas / NumPy** | Candles and indicators |
| **scikit-learn** | Gradient boosting for the ML filter |
| **Standard library web server** | Local dashboard, no framework |
| **python-dotenv** | `.env` settings |
| **pytest** | Test suite |

---

## 📂 Project Structure

```
ScalpForge/
├── scalpforge/
│   ├── config.py       # .env settings, kill switch file
│   ├── risk_guard.py   # the hard safety rules (pure Python, tested)
│   ├── controls.py     # dashboard trade settings, clamped to the hard limits
│   ├── strategy_select.py  # which strategies run (dashboard), with backtest scores
│   ├── mt5_link.py     # MT5 connection, candles, orders, close-all
│   ├── strategies.py   # the five scalping strategies
│   ├── backtest.py     # candle backtester with real bid/ask spread
│   ├── research.py     # held-out tuning and report
│   ├── ml_filter.py    # ML signal filter: training, held-out test, live scoring
│   ├── notifier.py     # Telegram alerts (background thread, token never logged)
│   ├── bot.py          # the trading loop
│   └── server.py       # local dashboard (127.0.0.1 only)
├── static/             # dashboard: index.html, scalpforge.css, scalpforge.js, TradeForge theme
├── reports/            # backtest.md, backtest.csv, candidates.json, ml_filter.md
├── state/              # kill switch, event log, candle cache (not in git)
├── tests/              # safety layer and backtester tests
├── requirements.txt
├── .env.example
└── README.md
```

---

## 🚀 Getting Started

### Prerequisites

- **Windows** with **Python 3.14**
- **MetaTrader 5** installed, with a **demo** account (log in yourself, or put the account number, password and server in `.env` to log in automatically), with **Tools > Options > Expert Advisors > Allow algorithmic trading** ticked (only needed once trading is on)

### Setup (Windows PowerShell)

```powershell
git clone https://github.com/Nosenga/ScalpForge.git
cd ScalpForge

# First time only
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env

# Start the dashboard and bot (opens your browser at http://127.0.0.1:8765)
.venv\Scripts\python.exe -m scalpforge
```

Port 8765 (`DASHBOARD_PORT` in `.env`) doesn't clash with the rest of the family (8000, 8001, 5021).

### Re-run the backtest

About 1 minute; `--refresh` downloads fresh candles.

```powershell
.venv\Scripts\python.exe -m scalpforge.research --refresh
```

### Run the tests

```powershell
.venv\Scripts\python.exe -m pytest -q
```

### Turning a strategy on (demo forward test)

Open the **Strategies** page on the dashboard. Every strategy is listed with what it is built for, its held-out backtest score on each symbol and timeframe (trades, win %, average R, verdict) and its best fit. Tick the symbol/timeframe rows you want and press **Save strategies**. The choice is saved in `state/strategies.json` and applies on the next candle, no restart needed. Only symbols in `ALLOWED_SYMBOLS` can be ticked. Switching a strategy off leaves its open trades alone; they still get their stop, target and time exit.

`STRATEGIES` in `.env` is only the starting list before you first save on the dashboard. Orders are only sent with `TRADING_ENABLED=true` in `.env`.

Leave `TRADING_ENABLED=false` first for a day to see the signals it would take in the Activity card on the Dashboard page.

---

## 📈 Trading Strategies

All in `scalpforge/strategies.py`.

| Name | Idea |
|---|---|
| `ema_pullback` | EMA 9 > 21 > 50, candle dips to EMA21 and closes back in trend |
| `bb_revert` | Close outside Bollinger(20,2) with RSI7 extreme in a flat market, target the middle band |
| `donchian_break` | Close beyond the 20-candle high/low while ATR is above its median |
| `rsi2_trend` | With the EMA200 trend, buy RSI2 < 10, sell RSI2 > 90 |
| `london_orb` | Break of the 06:00 UTC hour's range between 07:00 and 10:00, once a day |
| `ma_cross` | EMA9 crosses EMA21, only in the EMA200 trend direction (added 2026-12-18; lost or broke even on every symbol in the held-out test) |
| `ny_sweep` | NAS100, New York open 09:30-11:00 NY time: spike past yesterday's or the pre-market high/low, close back inside and past the last 5 candles' extreme, enter the other way; stop beyond the spike (structural). Walk-forward on USA100 M5: +0.12R over 80 trades, not proven. Watch-only (`reports/scripts/nas_sweep.py`) |
| `band_snap` | Gold M15 mean reversion: close beyond 3 sigma of the 20-candle Bollinger band, target the middle band, stop 1 ATR. Walk-forward +0.08R over 155 trades, not proven. Watch-only (`reports/mean_reversion.md`) |
| `smc_zone` | Price action (SMC), ScriptForge indicator rules: after a break of structure or liquidity sweep, buy a wick into a demand order block / bullish FVG in the discount half of the range (sells mirrored); stop 0.3 ATR beyond the zone, 2R target. Walk-forward on 23 symbols x M1/M5/M15: 0 of 69 passed, gold M5 -0.19R over 979 trades. Watch-only on gold M5 (`reports/smc_test.md`) |

Stops are ATR-based, targets a multiple of the stop. Trades still open after 60 candles (M1) or 36 candles (M5) are closed, as in the backtest. The same code drives the backtest and the live bot.

---

## 🧪 Backtest Results

> **Audit, 2026-12-18** (`reports/audit_2026-12-18.md`): candle times now follow HFM's New York-based summer time, the
> backtest charges the real spread (MT5 candles store the lowest spread), slippage and swap, and every setup is
> re-tested walk-forward (`python -m scalpforge.walkforward`: 6 windows, tune on 2, test the next, roll forward).
> Result: **0 of 276 strategy/symbol/timeframe combinations passed**, and before costs the median is 0R. The gold
> breakout is now -0.02R per trade. Costs are measured with `python -m scalpforge.costs`.


Before any demo trading, every strategy was tested on HFM demo history with the broker's real per-candle spread, tuned on the older 70% and judged only on the newest 30% (`reports/backtest.md`, regenerate with `python -m scalpforge.research`).

Result of the run on 2026-12-11: **0 of 50 strategy/symbol/timeframe combinations passed** (100+ held-out trades, average R > 0, t >= 2, still positive with 1.5x spread).

- Forex on M1/M5 loses badly: EURUSD, GBPUSD and USDJPY lose 0.3 to 0.5R per trade even after tuning. On EURUSD M1 the median spread (1.6 pips) is larger than the median candle range (ATR 1.1 pips), so the cost eats everything.
- Gold (XAUUSD) is the only market near breakeven: about +0.00R per trade over 4,104 held-out trades. That is no edge, just a cheaper spread relative to its moves.
- With zero spread, the strategies average about 0R. So a raw-spread account would cut the loss but not create a profit: there is no edge before costs to protect.
- Tuning mostly "worked" by picking strict spread filters that leave too few trades to mean anything, which is the same overfitting seen in TradeForge.

So ScalpForge ships in **watch-only mode** with **no strategies enabled**. Turning a strategy on, even on demo, is a forward test of something that did not pass, and the dashboard labels it "not proven".

---

## 🤖 ML Filter: tested, did not pass

`python -m scalpforge.ml_filter` trains a free local model (scikit-learn gradient boosting) that scores every strategy signal on XAUUSD and BTCUSD M5 and skips the low scores. It learns from ATR, spread vs ATR and stop, hour, day, trend, distance from EMA200, RSI, recent returns, Bollinger position, volume and the strategy and side. Train on the oldest 50%, pick the threshold on the next 20%, judge once on the newest 30%, with an embargo so no trade straddles a boundary. Report: `reports/ml_filter.md`.

Run on 2026-12-11 (held-out, real spread, risk-guard spread rule applied):

| Bot | Trades | Total R | Avg R | t |
|---|---|---|---|---|
| Plain | 5,556 | -438.8 | -0.079 | -4.86 |
| With ML filter | 1,196 | -39.6 | -0.033 | -0.95 |

The filter is real but not enough. It beat 98% of random filters that skip the same share of signals, and it took gold from a small loss to exactly breakeven (+0.001R over 967 trades). It did nothing for BTC (-0.18R per trade with or without it). It still loses overall, so it **did not pass**: `ML_FILTER=true` on its own is ignored (the dashboard says "refused").

To run it anyway as a demo experiment, set both lines below. The dashboard then shows a yellow "ML filter experiment" notice, and every safety limit still applies:

```
ML_FILTER=true
ML_FILTER_EXPERIMENT=true
```

The model is saved to `state/ml_filter.pkl` by `python -m scalpforge.ml_filter` with its verdict; a model that passes needs only `ML_FILTER=true`.

---

## 🧪 Gold: enter on touch vs wait for close (demo experiment)

`donchian_touch:XAUUSD:M5` is the gold breakout (`donchian_break`) entering the moment the bid breaks the prior
20-candle high/low, instead of waiting for the M5 candle to close. It borrows donchian_break's tested stop and target,
checks every poll (5 s), acts at most once per candle, and never on the candle the bot started in. It does not use the
ML filter (that model scores closed candles). On 1-minute gold history it made +0.06R per trade against 0.00R for
waiting, which is not strong enough to rule out luck (`reports/gold_touch_vs_close.md`), so it runs on demo beside the
close version. Each strategy may hold one gold position at a time (still inside the max open trades limit), every fill
logs its slippage, and the Results page shows closed trades, win % and average R for each.

## ⚙️ Trade Settings (dashboard)

The **Settings** page changes these without a restart. They are saved in `state/controls.json` and apply from the next signal:

| Setting | Meaning | Bounded by |
|---|---|---|
| Take profit (pips) | Fixed target per trade. `0` keeps the strategy's own exit (a multiple of the stop) | 5000 pips; skipped if the target is under 2x the spread |
| Lot size per trade | Size of each order | the lot cap |
| Lot cap | Largest order the bot may send | `MAX_LOT` in `.env`, and never above 1.0 |
| Max open trades | Open at once (one per symbol) | `MAX_POSITIONS` in `.env` |
| Max trades per day | New entries since 00:00 UTC | 100 |
| Entry orders | `Market` (default), `Limit` (buy limit below / sell limit above the price) or `Stop` (buy stop above / sell stop below). Each has a stop loss, a target and an expiry. A waiting order counts as an open trade; pausing the bot or the kill switch cancels it. Watch-only jobs and AI Desk keep market entries. Backtest: `reports/pending_orders.md` | distance 0.05-3 ATR, expiry 1-50 candles |

A pip target replaces the exit that was backtested, so live results can differ from the reports. The stop loss always comes from the strategy. The dashboard can't change DEMO-only, the daily loss stop, the spread filter or the kill switch. To allow bigger lots, raise `MAX_LOT` in `.env` and restart.

---

## 🔔 Telegram Alerts

ScalpForge uses the same Telegram bot as SignalForge; every message starts with "⚡ ScalpForge". It sends: started/stopped, trade opened (entry, SL, TP), trade closed (why, R and money), orders refused (at most once per 30 minutes per reason), and the kill switch / daily loss stop.

Copy `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` from SignalForge's `backend/.env` (local folder `lazy-trader-hub`) into ScalpForge's `.env` (never committed), restart, and press **Send a test message** on the Settings page.

---

## 🔒 Security Notes

- `.env`, `state/` and saved models are gitignored, so tokens and the kill switch state are never committed
- Demo accounts only, enforced in code; there is no setting for real money
- MT5 auto-login is optional. The password lives only in `.env` (gitignored): it is never shown on the dashboard, sent to Telegram, written to logs or kept in error messages. After a failed login ScalpForge waits 60 s before trying again, so a wrong password isn't hammered at the broker. Non-demo accounts are still refused for every order
- The dashboard listens on `127.0.0.1` only
- The Telegram token is never written to logs

---

## 📝 License

Private - Personal Project

---

### Built because I am way too lazy to be physically analyzing the market all the GAWD DAMN TIME ✌️🫩 by Godfrey Nosenga

**The TradeForge family:** [TradeForge](https://github.com/Nosenga/TradeForge) · [SignalForge](https://github.com/Nosenga/SignalForge) · [ScalpForge](https://github.com/Nosenga/ScalpForge) · [CryptoForge](https://github.com/Nosenga/CryptoForge)

**Last Updated**: 2026-12-11
