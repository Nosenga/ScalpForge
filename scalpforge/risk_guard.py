"""
Hard safety layer. EVERY order goes through check_order() first.

Pure Python, no MT5 import, so it is easy to test. Rules, strictest first:

1. Kill switch: the state/KILL_SWITCH file must not exist (dashboard button).
2. Master switch: TRADING_ENABLED=true in .env (default off).
3. DEMO accounts only. There is deliberately no setting to allow a real
   account; that needs a code change.
4. Symbol on ALLOWED_SYMBOLS.
5. Stop loss required, on the correct side of the entry price.
6. Lot size <= MAX_LOT.
7. Open ScalpForge positions < MAX_POSITIONS, and one per symbol.
8. Today's loss (from the balance at 00:00 UTC, counting open trades) under
   MAX_DAILY_LOSS_PERCENT. Once hit, the kill switch is turned on.
9. Spread filter: spread <= MAX_SPREAD_POINTS for the symbol (if set), and
   spread <= MAX_SPREAD_SL_FRACTION of the stop distance.
"""

from dataclasses import dataclass
from typing import Optional

from .config import Settings, kill_switch_on


@dataclass
class Decision:
    allowed: bool
    reason: str
    trip_kill_switch: bool = False

    def __bool__(self):
        return self.allowed


def check_order(symbol: str, action: str, lot: float, price: float,
                stop_loss: Optional[float], spread_points: float, point: float,
                account: dict, open_positions: list, day_start_balance: float,
                settings: Settings, kill_on: Optional[bool] = None,
                controls=None, trades_today: int = 0, tag: Optional[str] = None,
                losses_today: int = 0) -> Decision:
    """controls (dashboard settings) can only make the limits STRICTER than .env."""
    symbol = (symbol or "").upper()
    action = (action or "").upper()
    kill_on = kill_switch_on() if kill_on is None else kill_on

    if kill_on:
        return Decision(False, "Kill switch is ON (reset it on the dashboard)")
    if not settings.trading_enabled:
        return Decision(False, "Trading is off (TRADING_ENABLED=false in .env)")

    mode = str(account.get("trade_mode", "")).upper()
    if mode != "DEMO":
        return Decision(False, f"Refused: account is {mode or 'UNKNOWN'}; only DEMO accounts are allowed")

    if symbol not in settings.allowed_symbols:
        return Decision(False, f"{symbol} is not in ALLOWED_SYMBOLS")
    if action not in ("BUY", "SELL"):
        return Decision(False, f"Unknown action {action}")

    if stop_loss is None or stop_loss <= 0:
        return Decision(False, "Every order needs a stop loss")
    if (action == "BUY" and stop_loss >= price) or (action == "SELL" and stop_loss <= price):
        return Decision(False, "Stop loss is on the wrong side of the entry price")

    if lot <= 0 or lot > settings.max_lot:
        return Decision(False, f"Lot {lot} is above the MAX_LOT cap of {settings.max_lot}")
    if controls is not None and lot > controls.lot_cap:
        return Decision(False, f"Lot {lot} is above the dashboard lot cap of {controls.lot_cap}")

    max_open = settings.max_positions if controls is None else min(settings.max_positions, controls.max_open)
    if len(open_positions) >= max_open:
        return Decision(False, f"Already {len(open_positions)} open positions (max {max_open})")
    # Losing-trade day limit: losses so far + trades still open (each could still lose) must stay
    # below the limit, so a day can never end with more than MAX_LOSING_TRADES_DAY full losses.
    n = settings.max_losing_trades_day
    if n > 0 and losses_today + len(open_positions) >= n:
        return Decision(False, f"Daily losing-trade limit: {losses_today} lost today + {len(open_positions)} open "
                               f"reaches the limit of {n}; no new trades until 00:00 UTC")
    if controls is not None and trades_today >= controls.max_trades_day:
        return Decision(False, f"Already {trades_today} trades today (dashboard limit {controls.max_trades_day})")
    # One position per symbol; with a strategy tag (order comment), one per symbol per strategy,
    # so two strategies on the same symbol can be compared side by side (still within max_open).
    same = [p for p in open_positions if str(p.get("our_symbol", p.get("symbol", ""))).upper() == symbol]
    if tag:
        same = [p for p in same if str(p.get("comment", "")).startswith(tag)]
    if same:
        return Decision(False, f"A position on {symbol} is already open" + (f" for {tag}" if tag else ""))

    if day_start_balance and day_start_balance > 0:
        equity = float(account.get("equity", account.get("balance", 0)))
        loss_pct = (day_start_balance - equity) / day_start_balance * 100
        if loss_pct >= settings.max_daily_loss_pct:
            return Decision(False, f"Daily loss stop hit ({loss_pct:.2f}% >= {settings.max_daily_loss_pct}%)",
                            trip_kill_switch=True)

    sl_points = abs(price - stop_loss) / point if point else 0
    if sl_points <= 0:
        return Decision(False, "Stop loss distance is zero")
    if controls is not None and getattr(controls, "ignore_spread", False):
        return Decision(True, "OK (spread checks off on the dashboard)")
    cap = settings.max_spread_points.get(symbol)
    if cap is not None and spread_points > cap:
        return Decision(False, f"Spread {spread_points:.0f} pts is above the {cap} pt cap for {symbol}")
    if spread_points > settings.max_spread_sl_frac * sl_points:
        return Decision(False, f"Spread {spread_points:.0f} pts is more than "
                               f"{settings.max_spread_sl_frac:.0%} of the {sl_points:.0f} pt stop")

    return Decision(True, "OK")
