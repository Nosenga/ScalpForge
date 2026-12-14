"""
Small MT5 connector for stand-alone strategy scripts (e.g. strategies/blues_chaser.py).

It does not talk to MetaTrader5 itself: every call goes through
scalpforge.mt5_link, so each order still passes scalpforge.risk_guard
(kill switch, TRADING_ENABLED, DEMO accounts only, ALLOWED_SYMBOLS, stop loss
required, MAX_LOT, MAX_POSITIONS, one position per symbol per tag, daily loss
and spread limits). Settings and the optional MT5 auto-login come from .env,
exactly as for the ScalpForge bot.

Units: sl_distance and tp_distance are PRICE distances, not pips.
On XAUUSD 1.0 = one dollar of gold price (10 "gold pips" at 0.1 each);
on EURUSD 0.0001 = one pip.
"""

from typing import List, Optional

from scalpforge import mt5_link
from scalpforge.config import Settings

_settings: Optional[Settings] = None


def settings() -> Settings:
    """Load .env once and set up the optional MT5 auto-login."""
    global _settings
    if _settings is None:
        _settings = Settings.load()
        mt5_link.configure(_settings)
    return _settings


def get_tick(symbol: str) -> dict:
    """Live {'bid', 'ask', 'time'} for our symbol name (MT5_SYMBOL_MAP / suffix applied)."""
    return mt5_link.tick(symbol, settings())


def send_order(symbol: str, direction: str, volume: float, sl_distance: float,
               tp_distance: Optional[float] = None, comment: str = "ScalpForge") -> dict:
    """Market order. Returns mt5_link's dict: on success it has 'ticket', 'price' (fill),
    'lots', 'sl', 'tp'; on refusal {'success': False, 'reason': ...}. Never raises on refusal."""
    return mt5_link.place_order(symbol, direction, float(volume), float(sl_distance),
                                tp_distance, settings(), comment=comment)


def open_positions(symbol: Optional[str] = None, tag: Optional[str] = None) -> List[dict]:
    """Open ScalpForge positions (our MAGIC only), optionally for one symbol and/or comment tag."""
    out = []
    for p in mt5_link.positions(settings()):
        if symbol and str(p.get("our_symbol", "")).upper() != symbol.upper():
            continue
        if tag and not str(p.get("comment", "")).startswith(tag):
            continue
        out.append(p)
    return out


def close_position(ticket: int, comment: str = "ScalpForge close") -> bool:
    """Close one position by its MT5 ticket at market (its full volume).
    False if it failed or the position is no longer open."""
    for p in mt5_link.positions(settings()):
        if p["ticket"] == ticket:
            return bool(mt5_link.close_position(p, settings(), comment))
    return False
