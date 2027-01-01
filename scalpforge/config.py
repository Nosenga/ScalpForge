"""
ScalpForge settings, read from .env in the project folder (see .env.example).

Everything that can lose money defaults to OFF or to the smallest value.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List

from dotenv import load_dotenv

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATE_DIR = os.path.join(ROOT, "state")
REPORTS_DIR = os.path.join(ROOT, "reports")
STATIC_DIR = os.path.join(ROOT, "static")
KILL_FILE = os.path.join(STATE_DIR, "KILL_SWITCH")

load_dotenv(os.path.join(ROOT, ".env"))


def _bool(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in {"1", "true", "yes", "on"}


def _list(name: str, default: str) -> List[str]:
    return [s.strip() for s in os.getenv(name, default).split(",") if s.strip()]


def _map(name: str) -> Dict[str, str]:
    out = {}
    for pair in os.getenv(name, "").split(","):
        if "=" in pair:
            a, b = (s.strip() for s in pair.split("=", 1))
            if a and b:
                out[a.upper()] = b
    return out


@dataclass
class Settings:
    # --- master switches ---
    trading_enabled: bool = False          # TRADING_ENABLED: send real orders (to a DEMO account)
    # --- hard limits (risk_guard) ---
    max_lot: float = 0.01
    max_positions: int = 2
    max_daily_loss_pct: float = 2.0
    max_losing_trades_day: int = 0          # 0 = off; else no new trades after this many losses in a UTC day
    max_spread_points: Dict[str, int] = field(default_factory=dict)   # per symbol, in MT5 points
    max_spread_sl_frac: float = 0.25       # spread must be <= this share of the stop distance
    max_cost_sl_frac: float = 0.10         # spread + 2x measured slippage must be <= this share of the stop (0 = off)
    allowed_symbols: List[str] = field(default_factory=lambda: ["EURUSD", "XAUUSD"])
    # --- bot ---
    strategies: List[str] = field(default_factory=list)   # "strategy:SYMBOL:TF", e.g. "ema_pullback:XAUUSD:M5"
    lot: float = 0.01
    ml_filter: bool = False                # ML_FILTER: skip signals the ML model scores low (only if it passed)
    ml_experiment: bool = False            # ML_FILTER_EXPERIMENT: also allow a model that FAILED its test
    poll_seconds: int = 5
    magic: int = 880088
    symbol_map: Dict[str, str] = field(default_factory=dict)
    symbol_suffix: str = ""
    server_utc_offset: str = ""            # blank = measure from a live tick (only used when server_clock is "fixed")
    server_clock: str = "ny_close"         # ny_close = server time is New York time + 7 h (HFM: UTC+2 winter, +3 summer)
    # --- optional MT5 auto-login (blank = attach to the terminal already logged in) ---
    mt5_login: str = ""
    mt5_password: str = field(default="", repr=False)
    mt5_server: str = ""
    mt5_path: str = ""                     # terminal64.exe, only if MT5 is not found by itself
    # --- telegram (same bot as SignalForge) ---
    telegram_token: str = field(default="", repr=False)
    telegram_chat_id: str = ""
    # --- dashboard ---
    host: str = "127.0.0.1"
    port: int = 8765

    @classmethod
    def load(cls) -> "Settings":
        spreads = {}
        for k, v in _map("MAX_SPREAD_POINTS").items():
            try:
                spreads[k] = int(v)
            except ValueError:
                pass
        return cls(
            trading_enabled=_bool("TRADING_ENABLED"),
            max_lot=float(os.getenv("MAX_LOT", "0.01")),
            max_positions=int(os.getenv("MAX_POSITIONS", "2")),
            max_daily_loss_pct=float(os.getenv("MAX_DAILY_LOSS_PERCENT", "2.0")),
            max_losing_trades_day=max(0, int(os.getenv("MAX_LOSING_TRADES_DAY", "0") or 0)),
            max_spread_points=spreads,
            max_spread_sl_frac=float(os.getenv("MAX_SPREAD_SL_FRACTION", "0.25")),
            max_cost_sl_frac=max(0.0, float(os.getenv("MAX_COST_SL_FRACTION", "0.10") or 0)),
            allowed_symbols=[s.upper() for s in _list("ALLOWED_SYMBOLS", "EURUSD,XAUUSD")],
            strategies=_list("STRATEGIES", ""),
            lot=float(os.getenv("LOT", "0.01")),
            ml_filter=_bool("ML_FILTER"),
            ml_experiment=_bool("ML_FILTER_EXPERIMENT"),
            poll_seconds=int(os.getenv("POLL_SECONDS", "5")),
            magic=int(os.getenv("MAGIC", "880088")),
            symbol_map=_map("MT5_SYMBOL_MAP"),
            symbol_suffix=os.getenv("MT5_SYMBOL_SUFFIX", ""),
            server_utc_offset=os.getenv("MT5_SERVER_UTC_OFFSET_HOURS", "").strip(),
            server_clock=(os.getenv("MT5_SERVER_CLOCK", "ny_close").strip().lower() or "ny_close"),
            mt5_login=os.getenv("MT5_LOGIN", "").strip(),
            mt5_password=os.getenv("MT5_PASSWORD", ""),
            mt5_server=os.getenv("MT5_SERVER", "").strip(),
            mt5_path=os.getenv("MT5_PATH", "").strip().strip('"'),
            telegram_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
            telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
            host="127.0.0.1",                         # never configurable: local only
            port=int(os.getenv("DASHBOARD_PORT", "8765")),
        )


def kill_switch_on() -> bool:
    return os.path.exists(KILL_FILE)


def set_kill_switch(on: bool, reason: str = "") -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    if on:
        with open(KILL_FILE, "w", encoding="utf-8") as f:
            f.write(reason or "manual")
    elif os.path.exists(KILL_FILE):
        os.remove(KILL_FILE)
