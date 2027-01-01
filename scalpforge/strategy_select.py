"""
Which strategies run, picked on the dashboard and saved to state/strategies.json
so the choice survives restarts.

The first time (no saved file yet) the list starts from STRATEGIES in .env, so
nothing changes until you save on the dashboard. After that the saved list wins
and STRATEGIES in .env is ignored.

The dashboard can only pick symbols listed in ALLOWED_SYMBOLS in .env (a hard
limit it cannot change), and only the strategies and timeframes that exist.

catalog() joins every strategy with its held-out backtest results per symbol
and timeframe (reports/backtest.csv) for the strategy panel.
"""

import csv
import json
import os
import threading

from .config import REPORTS_DIR, STATE_DIR, Settings
from .strategies import EXTRA_STRATEGIES, LIVE_ONLY, STRATEGIES

PATH = os.path.join(STATE_DIR, "strategies.json")
TIMEFRAMES = ("M1", "M5", "M15")      # M15 only for watch-only jobs (see validate)
MAX_JOBS = 20
# Jan 2027 overhaul: ScalpForge concentrates on these three volatile markets. Other symbols stay in the
# backtest files (and the code) for re-testing, but the dashboard's strategy list only shows these.
MARKETS = ("XAUUSD", "USA100", "GER40")
_lock = threading.Lock()

# What each strategy is built for, in plain words.
ABOUT = {
    "ema_pullback": ("Trend pullback", "Steady trends: buys a dip to EMA21 when EMA9 > EMA21 > EMA50 (sells the mirror)."),
    "bb_revert": ("Range reversion", "Quiet, sideways markets: fades a close outside the Bollinger bands when RSI7 is extreme."),
    "donchian_break": ("Breakout", "Volatile moves: trades a close beyond the last 20 candles' high or low when ATR is above normal."),
    "rsi2_trend": ("Dip in a trend", "Strong trends: with the EMA200 trend, buys when RSI2 is under 10, sells when over 90."),
    "donchian_touch": ("Breakout, enter on touch", "Same as the breakout, but enters the moment price breaks the level instead of waiting for the candle to close. Demo experiment: earlier entries, more fake-outs, real fills slip."),
    "asia_range": ("Asian range breakout", "Gold: first M5 close beyond the 19:00-03:00 New York (Asia) range, between 03:00 and 11:00 NY; stop mid-range, 3R target, exit 16:00 NY (watch-only forward test, unproven)."),
    "smc_zone": ("Price action (SMC)", "ScriptForge's SMC rules: after a break of structure or a liquidity sweep, buy a wick into a demand order block or bullish FVG in the discount half of the range (sells the mirror); stop 0.3 ATR beyond the zone, 2R target (watch-only test)."),
    "band_snap": ("Band snapback", "Gold M15: a close more than 3 sigma outside the 20-candle Bollinger band, bet on the way back to the middle; stop 1 ATR (watch-only test, unproven)."),
    "ny_sweep": ("NY open sweep", "NAS100 at the New York open: price spikes past yesterday's or the pre-market high/low, then snaps back; trade the reversal (watch-only test)."),
    "ma_cross": ("MA crossover", "Trend starts: buys when EMA9 crosses above EMA21 (sells below), only in the direction of the EMA200 trend."),
    "london_orb": ("London open breakout", "Forex and gold at the London open: first break of the 06:00-06:59 UTC range, once a day."),
}


def parse(key: str):
    """'rsi2_trend:btcusd:m5' -> ('rsi2_trend', 'BTCUSD', 'M5'), or None if malformed."""
    parts = str(key).strip().split(":")
    if len(parts) != 3:
        return None
    name, sym, tf = parts[0].strip(), parts[1].strip().upper(), parts[2].strip().upper()
    if (name not in STRATEGIES and name not in LIVE_ONLY and name not in EXTRA_STRATEGIES) or tf not in TIMEFRAMES or not sym.replace(".", "").isalnum() or len(sym) > 20:
        return None
    return name, sym, tf


def validate(keys, s: Settings) -> list:
    """Raise ValueError with a plain message; return the cleaned, de-duplicated list."""
    if not isinstance(keys, list):
        raise ValueError("strategies must be a list")
    out = []
    for k in keys:
        p = parse(k)
        if p is None:
            raise ValueError(f"'{k}' is not a known strategy:SYMBOL:M1|M5")
        if p[2] == "M15":
            raise ValueError("M15 strategies are watch-only: they can't be switched on for trading")
        if p[1] not in s.allowed_symbols:
            raise ValueError(f"{p[1]} is not in ALLOWED_SYMBOLS in .env")
        key = ":".join(p)
        if key not in out:
            out.append(key)
    if len(out) > MAX_JOBS:
        raise ValueError(f"At most {MAX_JOBS} strategies at once")
    return out


def load(s: Settings) -> tuple:
    """(keys, source): the saved dashboard list, or STRATEGIES from .env if nothing is saved."""
    if os.path.exists(PATH):
        try:
            with open(PATH, encoding="utf-8") as f:
                saved = json.load(f)
            keys = [":".join(p) for p in map(parse, saved.get("strategies", [])) if p]
            return [k for k in dict.fromkeys(keys) if k.split(":")[1] in s.allowed_symbols][:MAX_JOBS], "dashboard"
        except (OSError, ValueError, AttributeError):
            pass
    return list(s.strategies), ".env"


MAX_WATCH = 60


def load_watch() -> list:
    """Watch-only jobs: they log and paper-trade their signals but never send an order.
    Any symbol MT5 offers is fine here (ALLOWED_SYMBOLS only limits real orders)."""
    if not os.path.exists(PATH):
        return []
    try:
        with open(PATH, encoding="utf-8") as f:
            saved = json.load(f)
        keys = [":".join(p) for p in map(parse, saved.get("watch", [])) if p]
        return list(dict.fromkeys(keys))[:MAX_WATCH]
    except (OSError, ValueError, AttributeError):
        return []


def save(keys: list, watch=None) -> None:
    """Save the trading list; the watch-only list is kept unless a new one is given."""
    os.makedirs(STATE_DIR, exist_ok=True)
    with _lock:
        if watch is None:
            watch = load_watch()
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"strategies": keys, "watch": watch}, f, indent=2)
        os.replace(tmp, PATH)


def _f(x, kind=float):
    try:
        return kind(x)
    except (TypeError, ValueError):
        return None


def verdict(row: dict) -> str:
    if row.get("candidate"):
        return "passed"
    avg, n = row.get("avg_r"), row.get("trades") or 0
    if avg is None or n == 0:
        return "no data"
    if n < 30:
        return "too few trades"
    if avg > 0.02:
        return "positive, not proven"      # made money on the test, but failed the candidate bar
    return "break-even" if avg >= -0.02 else "losing"


def catalog(enabled: list, s: Settings) -> list:
    """Every strategy with its backtest per symbol/timeframe, best first, and which ones are on."""
    rows = {}
    for name in ("backtest.csv", "backtest_indices.csv"):
        path = os.path.join(REPORTS_DIR, name)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                rows.setdefault(r["strategy"], []).append({
                    "key": f"{r['strategy']}:{r['symbol']}:{r['tf']}",
                    "symbol": r["symbol"], "tf": r["tf"], "settings": r.get("picked", ""),
                    "trades": _f(r.get("test_trades"), int), "win_pct": _f(r.get("test_win_pct")),
                    "avg_r": _f(r.get("test_avg_r")), "t": _f(r.get("test_t")),
                    "total_r": _f(r.get("test_total_r")), "stress_avg_r": _f(r.get("stress_avg_r")),
                    "test_period": r.get("test_period", ""), "candidate": r.get("candidate") == "True"})
    # live-only strategies were tested on 1-minute candles, not by the candle backtester
    rows.setdefault("donchian_touch", []).append({
        "key": "donchian_touch:XAUUSD:M5", "symbol": "XAUUSD", "tf": "M5",
        "settings": "SL 2.5xATR, RR 2.0 (1-minute simulation, worst-case fills)", "trades": 499,
        "win_pct": 40.7, "avg_r": 0.057, "t": 1.04, "total_r": 28.4, "stress_avg_r": 0.046,
        "test_period": "2026-09-04 to 2026-12-11", "candidate": False})
    out = []
    for name in [*STRATEGIES, *LIVE_ONLY]:
        combos = rows.get(name, [])
        # also list enabled combos that were never backtested (e.g. a coin added to .env later)
        for k in enabled:
            p = parse(k)
            if p and p[0] == name and not any(c["key"] == k for c in combos):
                combos.append({"key": k, "symbol": p[1], "tf": p[2], "settings": "default (never backtested)",
                               "trades": None, "win_pct": None, "avg_r": None, "t": None, "total_r": None,
                               "stress_avg_r": None, "test_period": "", "candidate": False})
        combos = [c for c in combos if c["symbol"] in MARKETS or c["key"] in enabled]
        for c in combos:
            c["verdict"] = verdict(c)
            c["enabled"] = c["key"] in enabled
            c["allowed"] = c["symbol"] in s.allowed_symbols
        combos.sort(key=lambda c: (c["avg_r"] is None, -(c["avg_r"] or 0)))
        scored = [c for c in combos if c["avg_r"] is not None and (c["trades"] or 0) >= 30]
        best = scored[0] if scored else None
        title, about = ABOUT.get(name, (name, ""))
        out.append({"name": name, "title": title, "about": about,
                    "best": {"symbol": best["symbol"], "tf": best["tf"], "avg_r": best["avg_r"],
                             "win_pct": best["win_pct"], "verdict": best["verdict"]} if best else None,
                    "passed": any(c["candidate"] for c in combos), "combos": combos})
    return out
