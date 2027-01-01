"""
Trade settings you can change on the dashboard, saved to state/controls.json
so they survive restarts.

    lot               lot size per trade
    lot_cap           largest lot the bot may ever send
    max_open          most ScalpForge trades open at once
    max_trades_day    most new trades per UTC day
    tp_pips           take profit in pips; 0 = use the strategy's tested exit
    risk_pct          % of equity to lose if the stop is hit; the lot is worked out per
                      trade from the stop distance and the symbol's tick value (so gold,
                      silver and NAS100 risk the same money). 0 = use the fixed lot.
                      Still capped by the lot cap; a trade whose minimum lot would risk
                      more than this is skipped, never rounded up.
    entry_type        "market" (enter at once), "limit" (buy limit below / sell limit above the
                      price) or "stop" (buy stop above / sell stop below the price)
    entry_atr         how far from the price the limit/stop order goes, in ATRs
    entry_expiry      candles before an unfilled limit/stop order is cancelled

The dashboard can only move these INSIDE the hard limits from .env, which it
cannot change: lot_cap <= MAX_LOT, max_open <= MAX_POSITIONS. Demo-only, the
daily loss stop, the stop loss requirement and the spread filter are not
settings at all. To allow bigger lots you must raise MAX_LOT in .env yourself
(and the code never accepts more than ABSOLUTE_MAX_LOT whatever .env says).
"""

import json
import os
import threading
from dataclasses import asdict, dataclass

from .config import STATE_DIR, Settings

PATH = os.path.join(STATE_DIR, "controls.json")
ABSOLUTE_MAX_LOT = 1.0
MAX_TRADES_DAY = 100
MAX_TP_PIPS = 5000
MAX_RISK_PCT = 5.0
ENTRY_TYPES = ("market", "limit", "stop")
MAX_ENTRY_ATR = 3.0
MAX_ENTRY_EXPIRY = 50
_lock = threading.Lock()


@dataclass
class Controls:
    lot: float = 0.01
    lot_cap: float = 0.01
    max_open: int = 2
    max_trades_day: int = 10
    tp_pips: float = 0.0
    risk_pct: float = 0.0
    entry_type: str = "market"
    entry_atr: float = 0.5
    entry_expiry: int = 12
    ignore_spread: bool = False      # dashboard opt-in: skip every spread check (costs are still paid)
    filter_mode: str = "strict"      # "relaxed": signals the entry filters skip are paper-traded as "<job> relaxed"


def hard_limits(s: Settings) -> dict:
    return {"max_lot": min(s.max_lot, ABSOLUTE_MAX_LOT), "max_open": max(1, s.max_positions),
            "max_trades_day": MAX_TRADES_DAY, "max_tp_pips": MAX_TP_PIPS, "lot_step": 0.01}


def validate(data: dict, s: Settings) -> Controls:
    """Raise ValueError with a plain message if anything is outside the hard limits."""
    h = hard_limits(s)

    def num(key, kind):
        if key not in data:
            raise ValueError(f"{key} is missing")
        try:
            v = kind(data[key])
        except (TypeError, ValueError):
            raise ValueError(f"{key} must be a number") from None
        if v != v:                                   # NaN
            raise ValueError(f"{key} must be a number")
        return v

    lot_cap = round(num("lot_cap", float), 2)
    lot = round(num("lot", float), 2)
    max_open = num("max_open", int)
    trades = num("max_trades_day", int)
    tp = round(num("tp_pips", float), 1)
    risk = round(float(data.get("risk_pct") or 0), 2) if "risk_pct" in data else 0.0
    ign = data.get("ignore_spread", False)
    if not isinstance(ign, bool):
        raise ValueError("ignore_spread must be true or false")
    mode = data.get("filter_mode", "strict")
    if mode not in ("strict", "relaxed"):
        raise ValueError("Filter mode must be strict or relaxed")
    etype = data.get("entry_type", "market")
    if etype not in ENTRY_TYPES:
        raise ValueError("Entry type must be market, limit or stop")
    eatr = round(num("entry_atr", float), 2) if "entry_atr" in data else 0.5
    eexp = num("entry_expiry", int) if "entry_expiry" in data else 12
    if not 0.05 <= eatr <= MAX_ENTRY_ATR:
        raise ValueError(f"Order distance must be between 0.05 and {MAX_ENTRY_ATR:g} ATR")
    if not 1 <= eexp <= MAX_ENTRY_EXPIRY:
        raise ValueError(f"Order expiry must be between 1 and {MAX_ENTRY_EXPIRY} candles")
    if not 0.01 <= lot_cap <= h["max_lot"]:
        raise ValueError(f"Lot cap must be between 0.01 and {h['max_lot']} (MAX_LOT in .env)")
    if not 0.01 <= lot <= lot_cap:
        raise ValueError(f"Lot size must be between 0.01 and the lot cap ({lot_cap})")
    if not 1 <= max_open <= h["max_open"]:
        raise ValueError(f"Open trades must be between 1 and {h['max_open']} (MAX_POSITIONS in .env)")
    if not 1 <= trades <= MAX_TRADES_DAY:
        raise ValueError(f"Trades per day must be between 1 and {MAX_TRADES_DAY}")
    if not (tp == 0 or 1 <= tp <= MAX_TP_PIPS):
        raise ValueError(f"Take profit must be 0 (strategy exit) or 1 to {MAX_TP_PIPS} pips")
    if not (risk == risk and 0 <= risk <= MAX_RISK_PCT):
        raise ValueError(f"Risk per trade must be 0 (fixed lot) to {MAX_RISK_PCT}%")
    return Controls(lot=lot, lot_cap=lot_cap, max_open=max_open, max_trades_day=trades, tp_pips=tp, risk_pct=risk,
                    ignore_spread=ign, entry_type=etype, entry_atr=eatr, entry_expiry=eexp, filter_mode=mode)


def load(s: Settings) -> Controls:
    """Saved controls, clamped to today's hard limits (they may have been lowered in .env)."""
    h = hard_limits(s)
    c = Controls(lot=min(s.lot, h["max_lot"]), lot_cap=h["max_lot"], max_open=h["max_open"])
    if os.path.exists(PATH):
        try:
            with open(PATH, encoding="utf-8") as f:
                saved = json.load(f)
            c = Controls(**{k: saved[k] for k in asdict(c) if k in saved})
        except (OSError, ValueError, TypeError):
            pass
    c.lot_cap = min(max(c.lot_cap, 0.01), h["max_lot"])
    c.lot = min(max(c.lot, 0.01), c.lot_cap)
    c.max_open = min(max(int(c.max_open), 1), h["max_open"])
    c.max_trades_day = min(max(int(c.max_trades_day), 1), MAX_TRADES_DAY)
    c.tp_pips = c.tp_pips if 0 <= c.tp_pips <= MAX_TP_PIPS else 0.0
    try:
        c.risk_pct = float(c.risk_pct) if 0 <= float(c.risk_pct) <= MAX_RISK_PCT else 0.0
        c.ignore_spread = c.ignore_spread is True
    except (TypeError, ValueError):
        c.risk_pct = 0.0
    try:
        ok = c.entry_type in ENTRY_TYPES and 0.05 <= float(c.entry_atr) <= MAX_ENTRY_ATR \
            and 1 <= int(c.entry_expiry) <= MAX_ENTRY_EXPIRY
    except (TypeError, ValueError):
        ok = False
    if not ok:
        c.entry_type, c.entry_atr, c.entry_expiry = "market", 0.5, 12
    if c.filter_mode not in ("strict", "relaxed"):
        c.filter_mode = "strict"
    return c


def save(c: Controls) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    with _lock:
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(c), f, indent=2)
        os.replace(tmp, PATH)


def risk_lot(equity: float, risk_pct: float, sl_dist: float, meta: dict, lot_cap: float):
    """Lot that loses about risk_pct of equity at the stop, rounded DOWN to the volume step.

    Returns (lot, money_at_risk) or (None, money_at_minimum_lot) when even the minimum lot risks more.
    """
    per_price = meta["tick_value"] / meta["tick_size"] if meta.get("tick_size") else 0.0
    loss_per_lot = sl_dist * per_price
    if loss_per_lot <= 0 or equity <= 0:
        return None, 0.0
    step = meta.get("volume_step") or 0.01
    vmin = meta.get("volume_min") or step
    lots = equity * risk_pct / 100 / loss_per_lot
    lots = min(lots, lot_cap)
    lots = int(lots / step + 1e-9) * step
    if lots < vmin - 1e-9:
        return None, round(vmin * loss_per_lot, 2)
    return round(lots, 2), round(lots * loss_per_lot, 2)


def pip_size(symbol: str, point: float) -> float:
    """1 pip in price: 0.0001 for most FX (0.01 for JPY), 0.10 for gold, 1.00 for BTC."""
    symbol = symbol.upper()
    if symbol.startswith("BTC"):
        return 1.0
    if symbol.startswith("XAU"):
        return 0.1
    if "JPY" in symbol:
        return 0.01
    return point * 10 if point < 0.001 else point
