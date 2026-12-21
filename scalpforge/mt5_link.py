"""
Everything that talks to the MT5 terminal, through the free official
MetaTrader5 package (Windows only). Adapted from TradeForge's mt5_executor.py
and mt5_data.py.

Login: if MT5_LOGIN, MT5_PASSWORD and MT5_SERVER are set in .env, ScalpForge
starts the MT5 terminal (it must be installed) and logs into that account
itself. Otherwise it attaches to the terminal that is already open and logged
in. The password is only passed to MetaTrader5.initialize/login: it is never
logged, shown on the dashboard, sent to Telegram or written anywhere else.
The risk guard still refuses anything but a DEMO account.

Every ScalpForge order carries MAGIC; close_all() and the bot only touch
positions with that magic number, so manual trades are left alone.
"""

import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import numpy as np
import pandas as pd

from . import risk_guard
from .config import Settings, set_kill_switch

DEVIATION_POINTS = 10
TRADE_RETCODE_DONE = 10009
TRADE_RETCODE_PLACED = 10008
PROBE_SYMBOLS = ("EURUSD", "XAUUSD", "BTCUSD")
DEFAULT_OFFSET_HOURS = 2
_probe_seen = {}

_mt5 = None
_offset_hours: Optional[int] = None
_login = {}            # set by configure(): login, password, server, path
_login_checked = False # True once the terminal is on the configured account
last_login_error = ""  # safe to show: never contains the password
_retry_at = 0.0        # after a failed login, wait before trying again (wrong passwords get accounts blocked)
LOGIN_RETRY_SECONDS = 60


def configure(s: Settings) -> None:
    """Remember the optional auto-login from .env (call once at start-up)."""
    global _login, _login_checked
    _login = {}
    _login_checked = False
    if s.mt5_login or s.mt5_password or s.mt5_server:
        if not (s.mt5_login and s.mt5_password and s.mt5_server):
            raise RuntimeError("Set all three of MT5_LOGIN, MT5_PASSWORD and MT5_SERVER in .env, or none")
        try:
            login = int(s.mt5_login)
        except ValueError:
            raise RuntimeError("MT5_LOGIN must be the account number (digits only)") from None
        _login = {"login": login, "password": s.mt5_password, "server": s.mt5_server, "path": s.mt5_path}


def login_info() -> dict:
    """What the dashboard may show about the login (never the password)."""
    return {"auto_login": bool(_login), "login": _login.get("login"), "server": _login.get("server"),
            "error": last_login_error}


def _safe_error(mt5) -> str:
    err = str(mt5.last_error())
    pw = _login.get("password")
    return err.replace(pw, "***") if pw else err


def _load():
    global _mt5
    if _mt5 is None:
        try:
            import MetaTrader5 as mt5  # noqa: N813
        except ImportError as e:
            raise RuntimeError("MetaTrader5 package missing: pip install MetaTrader5 (Windows only)") from e
        _mt5 = mt5
    return _mt5


def connect():
    global _login_checked, last_login_error, _retry_at
    mt5 = _load()
    if not _login:
        if mt5.terminal_info() is None and not mt5.initialize():
            raise RuntimeError(f"Could not reach the MT5 terminal: {mt5.last_error()}. "
                               "Is MetaTrader 5 open and logged in? (Or set MT5_LOGIN/MT5_PASSWORD/MT5_SERVER in .env)")
        return mt5
    if last_login_error and time.time() < _retry_at:
        raise RuntimeError(last_login_error + f" Retrying in {int(_retry_at - time.time())} s.")
    if mt5.terminal_info() is None:
        _login_checked = False
        kw = {k: _login[k] for k in ("login", "password", "server")}
        ok = (mt5.initialize(_login["path"], timeout=60000, **kw) if _login["path"]
              else mt5.initialize(timeout=60000, **kw))
        if not ok:
            last_login_error = (f"MT5 login to {_login['login']} on {_login['server']} failed: {_safe_error(mt5)}. "
                                "Check MT5_LOGIN, MT5_PASSWORD, MT5_SERVER (and MT5_PATH if MT5 is not found).")
            _retry_at = time.time() + LOGIN_RETRY_SECONDS
            raise RuntimeError(last_login_error)
    if not _login_checked:
        info = mt5.account_info()
        if info is None or info.login != _login["login"]:
            if not mt5.login(_login["login"], password=_login["password"], server=_login["server"]):
                last_login_error = (f"MT5 login to {_login['login']} on {_login['server']} failed: "
                                    f"{_safe_error(mt5)}. Check MT5_LOGIN, MT5_PASSWORD and MT5_SERVER in .env.")
                _retry_at = time.time() + LOGIN_RETRY_SECONDS
                raise RuntimeError(last_login_error)
        _login_checked = True
        last_login_error = ""
    return mt5


def broker_symbol(symbol: str, s: Settings) -> str:
    symbol = symbol.upper()
    return s.symbol_map.get(symbol, symbol + s.symbol_suffix)


def our_symbol(broker: str, s: Settings) -> str:
    for ours, theirs in s.symbol_map.items():
        if theirs == broker:
            return ours
    if s.symbol_suffix and broker.endswith(s.symbol_suffix):
        return broker[: -len(s.symbol_suffix)].upper()
    return broker.upper()


def timeframe(mt5, tf: str):
    table = {"M1": mt5.TIMEFRAME_M1, "M5": mt5.TIMEFRAME_M5, "M15": mt5.TIMEFRAME_M15}
    if tf.upper() not in table:
        raise ValueError(f"Unsupported timeframe {tf}")
    return table[tf.upper()]


NY = None


def _ny():
    global NY
    if NY is None:
        from zoneinfo import ZoneInfo
        NY = ZoneInfo("America/New_York")
    return NY


def _ny_close_offset(utc_now: datetime) -> int:
    """Server = New York + 7 h: 2 in the northern winter, 3 while the US is on daylight time."""
    return 7 + int(utc_now.astimezone(_ny()).utcoffset().total_seconds() // 3600)


def server_to_utc(t: pd.Series, s: Settings) -> pd.Series:
    """Naive server times -> naive UTC, candle by candle (so summer history is right too).

    Checked on HFM: US jobs reports (08:30 New York) sit at 15:30 server time in both
    summer and winter, i.e. the server clock follows New York's daylight saving.
    """
    if getattr(s, "server_clock", "fixed") == "ny_close":
        local = t - pd.Timedelta(hours=7)
        amb = np.ones(len(local), dtype=bool)
        return (local.dt.tz_localize(_ny(), ambiguous=amb, nonexistent="shift_forward")
                .dt.tz_convert("UTC").dt.tz_localize(None))
    return t - pd.Timedelta(hours=server_offset_hours(s))


def server_offset_hours(s: Settings) -> int:
    """Hours to SUBTRACT from MT5 server time to get UTC (HFM: +2 winter, +3 summer).

    Measured from a LIVE tick: the freshest of a few symbols (BTC trades at
    weekends), and only once that tick has been seen to change, which proves
    prices are arriving now. A stale Friday-close tick can otherwise line up
    with a whole hour and give a wildly wrong offset (it did, on 2026-12-12).
    Once measured it is kept for the life of the process.
    Set MT5_SERVER_UTC_OFFSET_HOURS in .env to skip all this.
    """
    global _offset_hours
    if getattr(s, "server_clock", "fixed") == "ny_close":
        return _ny_close_offset(datetime.now(timezone.utc))
    if s.server_utc_offset:
        return int(s.server_utc_offset)
    if _offset_hours is not None:
        return _offset_hours
    mt5 = connect()
    best = None
    for name in PROBE_SYMBOLS:
        tick = mt5.symbol_info_tick(broker_symbol(name, s))
        if tick is not None and getattr(tick, "time", 0) and (best is None or tick.time > best[1]):
            best = (name, tick.time)
    if best is not None:
        prev = _probe_seen.get(best[0])
        _probe_seen[best[0]] = best[1]
        if prev is not None and best[1] != prev:          # the tick moved: it is live
            diff = best[1] - time.time()
            hours = round(diff / 3600)
            if abs(diff - hours * 3600) <= 120 and -12 <= hours <= 14:
                _offset_hours = hours
                return hours
    return DEFAULT_OFFSET_HOURS


def symbol_meta(symbol: str, s: Settings) -> dict:
    mt5 = connect()
    sym = broker_symbol(symbol, s)
    info = mt5.symbol_info(sym)
    if info is None:
        raise RuntimeError(f"{sym} is not offered by this broker (check MT5_SYMBOL_MAP / MT5_SYMBOL_SUFFIX)")
    if not info.visible:
        mt5.symbol_select(sym, True)
    return {"broker": sym, "point": float(info.point), "digits": int(info.digits),
            "spread": int(info.spread), "tick_value": float(info.trade_tick_value),
            "tick_size": float(info.trade_tick_size), "volume_min": float(info.volume_min),
            "volume_step": float(info.volume_step), "stops_level": int(info.trade_stops_level),
            "filling_mode": int(getattr(info, "filling_mode", 0))}


def tick(symbol: str, s: Settings) -> dict:
    """Live bid/ask."""
    mt5 = connect()
    t = mt5.symbol_info_tick(broker_symbol(symbol, s))
    if t is None:
        raise RuntimeError(f"No price for {symbol}")
    return {"bid": float(t.bid), "ask": float(t.ask), "time": int(t.time)}


def rates(symbol: str, tf: str, count: int, s: Settings) -> pd.DataFrame:
    """Candles, OLDEST first, with UTC open time, bid OHLC, tick volume and spread (points)."""
    mt5 = connect()
    sym = broker_symbol(symbol, s)
    mt5.symbol_select(sym, True)
    r = None
    for n in (count, 99000, 50000, 20000):
        if n > count:
            continue
        r = mt5.copy_rates_from_pos(sym, timeframe(mt5, tf), 0, int(n))
        if r is not None and len(r):
            break
    if r is None or len(r) == 0:
        raise RuntimeError(f"MT5 returned no candles for {sym} {tf}: {mt5.last_error()}")
    df = pd.DataFrame(r)
    df["time"] = server_to_utc(pd.to_datetime(df["time"], unit="s"), s)
    df = df.rename(columns={"tick_volume": "volume"})
    return df[["time", "open", "high", "low", "close", "volume", "spread"]].reset_index(drop=True)


def account() -> dict:
    mt5 = connect()
    info = mt5.account_info()
    if info is None:
        raise RuntimeError(f"No account info from MT5: {mt5.last_error()}")
    modes = {getattr(mt5, "ACCOUNT_TRADE_MODE_DEMO", 0): "DEMO",
             getattr(mt5, "ACCOUNT_TRADE_MODE_CONTEST", 1): "CONTEST",
             getattr(mt5, "ACCOUNT_TRADE_MODE_REAL", 2): "REAL"}
    return {"login": info.login, "server": info.server, "currency": info.currency,
            "trade_mode": modes.get(info.trade_mode, "UNKNOWN"), "balance": float(info.balance),
            "equity": float(info.equity), "margin_free": float(info.margin_free),
            "leverage": info.leverage}


def positions(s: Settings, only_ours: bool = True) -> list:
    mt5 = connect()
    out = []
    for p in mt5.positions_get() or ():
        if only_ours and p.magic != s.magic:
            continue
        out.append({"ticket": p.ticket, "symbol": p.symbol, "our_symbol": our_symbol(p.symbol, s),
                    "action": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
                    "lots": float(p.volume), "entry": float(p.price_open),
                    "sl": float(p.sl) or None, "tp": float(p.tp) or None,
                    "profit": float(p.profit), "comment": p.comment,
                    "opened": _utc(p.time, s).isoformat()})
    return out


def pending_orders(s: Settings) -> list:
    """ScalpForge's limit/stop orders still waiting at the broker (magic number)."""
    mt5 = connect()
    kinds = {mt5.ORDER_TYPE_BUY_LIMIT: ("BUY", "limit"), mt5.ORDER_TYPE_SELL_LIMIT: ("SELL", "limit"),
             mt5.ORDER_TYPE_BUY_STOP: ("BUY", "stop"), mt5.ORDER_TYPE_SELL_STOP: ("SELL", "stop")}
    out = []
    for o in mt5.orders_get() or ():
        if o.magic != s.magic or o.type not in kinds:
            continue
        action, kind = kinds[o.type]
        out.append({"ticket": o.ticket, "symbol": o.symbol, "our_symbol": our_symbol(o.symbol, s),
                    "action": action, "kind": kind, "lots": float(o.volume_current), "entry": float(o.price_open),
                    "sl": float(o.sl) or None, "tp": float(o.tp) or None, "comment": o.comment,
                    "placed": _utc(o.time_setup, s).isoformat(),
                    "expires": _utc(o.time_expiration, s).isoformat() if o.time_expiration else None})
    return out


def _utc(server_ts: int, s: Settings) -> datetime:
    """MT5 stamps positions and deals in broker server time; convert to real UTC."""
    if getattr(s, "server_clock", "fixed") == "ny_close":
        t = server_to_utc(pd.Series([pd.to_datetime(server_ts, unit="s")]), s).iloc[0]
        return t.to_pydatetime().replace(tzinfo=timezone.utc)
    return datetime.fromtimestamp(server_ts - server_offset_hours(s) * 3600, timezone.utc)


def _today_window(s: Settings):
    """Today 00:00 UTC to now, expressed in server time as MT5's history functions expect."""
    off = timedelta(hours=server_offset_hours(s))
    now = datetime.now(timezone.utc)
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    return midnight + off, now + off + timedelta(hours=1)


def day_start_balance(acc: dict, s: Settings) -> float:
    """Balance at 00:00 UTC = current balance minus today's closed results."""
    mt5 = connect()
    deals = mt5.history_deals_get(*_today_window(s)) or ()
    today = sum(float(d.profit) + float(getattr(d, "commission", 0)) + float(getattr(d, "swap", 0))
                for d in deals if d.type in (mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL))
    return acc["balance"] - today


def today_deals(s: Settings) -> list:
    mt5 = connect()
    out = []
    for d in mt5.history_deals_get(*_today_window(s)) or ():
        if d.magic != s.magic or d.entry != getattr(mt5, "DEAL_ENTRY_OUT", 1):
            continue
        out.append({"ticket": d.ticket, "symbol": d.symbol, "lots": float(d.volume),
                    "price": float(d.price), "profit": float(d.profit) + float(getattr(d, "commission", 0))
                    + float(getattr(d, "swap", 0)),
                    "comment": d.comment,
                    "time": _utc(d.time, s).isoformat()})
    return out


def trades_today(s: Settings) -> int:
    """New ScalpForge trades opened since 00:00 UTC (entry deals with our magic number)."""
    mt5 = connect()
    return sum(1 for d in mt5.history_deals_get(*_today_window(s)) or ()
               if d.magic == s.magic and d.entry == getattr(mt5, "DEAL_ENTRY_IN", 0))


def losing_trades_today(s: Settings) -> int:
    """ScalpForge trades closed at a loss (after commission and swap) since 00:00 UTC."""
    return sum(1 for d in today_deals(s) if d["profit"] < 0)


def closed_info(ticket: int) -> dict:
    """How a position ended: exit price, money result and why (SL, TP, bot/manual close)."""
    mt5 = connect()
    deals = mt5.history_deals_get(position=ticket) or ()
    outs = [d for d in deals if d.entry == getattr(mt5, "DEAL_ENTRY_OUT", 1)]
    if not outs:
        return {}
    d = outs[-1]
    reasons = {getattr(mt5, "DEAL_REASON_SL", 4): "stop loss", getattr(mt5, "DEAL_REASON_TP", 5): "take profit",
               getattr(mt5, "DEAL_REASON_SO", 6): "stop out", getattr(mt5, "DEAL_REASON_EXPERT", 3): "closed by bot"}
    profit = sum(float(x.profit) + float(getattr(x, "commission", 0)) + float(getattr(x, "swap", 0)) for x in outs)
    reason = reasons.get(d.reason, "closed manually")
    if reason == "closed by bot" and "time" in (d.comment or ""):
        reason = "time exit"
    elif reason == "closed by bot" and "kill" in (d.comment or ""):
        reason = "kill switch"
    return {"price": float(d.price), "profit": profit, "reason": reason}


def _filling(mt5, flags: int) -> int:
    if flags & 1:
        return mt5.ORDER_FILLING_FOK
    if flags & 2:
        return mt5.ORDER_FILLING_IOC
    return mt5.ORDER_FILLING_RETURN


def _guard(symbol, action, lot, price, sl, spread_pts, meta, s, comment, controls):
    """risk_guard for market and pending orders alike. Returns a refusal dict, or None when allowed.
    Waiting limit/stop orders count as open trades, since each may fill at any moment."""
    acc = account()
    waiting = pending_orders(s)
    decision = risk_guard.check_order(
        symbol=symbol, action=action, lot=lot, price=price, stop_loss=sl,
        spread_points=spread_pts, point=meta["point"], account=acc,
        open_positions=positions(s) + waiting, day_start_balance=day_start_balance(acc, s), settings=s,
        controls=controls, trades_today=trades_today(s) + len(waiting) if controls is not None else 0, tag=comment,
        losses_today=losing_trades_today(s) if s.max_losing_trades_day > 0 else 0)
    if decision:
        return None
    if decision.trip_kill_switch:
        set_kill_switch(True, decision.reason)
    return {"success": False, "reason": decision.reason}


def pending_request(mt5, symbol: str, action: str, kind: str, lot: float, sl_distance: float, tp_distance,
                    expiry_minutes: float, s: Settings, comment: str, distance=None, level=None) -> dict:
    """Build a limit/stop order. Price: `distance` away from the live quote, or `level` (a chart/bid price;
    a buy stop there gets the spread added, because buys trigger on the ask). Raises ValueError if impossible."""
    meta = symbol_meta(symbol, s)
    sym, d = meta["broker"], meta["digits"]
    t = mt5.symbol_info_tick(sym)
    if t is None:
        raise ValueError(f"No price for {sym}")
    action = action.upper()
    if action not in ("BUY", "SELL") or kind not in ("limit", "stop"):
        raise ValueError(f"Unknown order {action} {kind}")
    sign = 1 if action == "BUY" else -1
    quote = t.ask if sign == 1 else t.bid
    away = sign if kind == "stop" else -sign              # +1: the order sits above the price
    if level is not None:
        price = level + (t.ask - t.bid if sign == 1 else 0)
    else:
        price = quote + away * float(distance)
    price = round(price, d)
    if (price - quote) * away <= meta["stops_level"] * meta["point"]:
        raise ValueError(f"{action} {kind} at {price} is too close to the price ({quote}) or already passed")
    typ = {("BUY", "limit"): mt5.ORDER_TYPE_BUY_LIMIT, ("SELL", "limit"): mt5.ORDER_TYPE_SELL_LIMIT,
           ("BUY", "stop"): mt5.ORDER_TYPE_BUY_STOP, ("SELL", "stop"): mt5.ORDER_TYPE_SELL_STOP}[action, kind]
    req = {"action": mt5.TRADE_ACTION_PENDING, "symbol": sym, "volume": float(lot), "type": typ, "price": price,
           "sl": float(round(price - sign * sl_distance, d)),
           "tp": float(round(price + sign * tp_distance, d)) if tp_distance else 0.0,
           "magic": s.magic, "comment": comment[:31], "type_filling": mt5.ORDER_FILLING_RETURN,
           "type_time": mt5.ORDER_TIME_GTC}
    info = mt5.symbol_info(sym)
    if int(getattr(info, "expiration_mode", 0)) & 4:      # broker cancels it by itself, even if ScalpForge is off
        now = datetime.now(timezone.utc).timestamp() + server_offset_hours(s) * 3600
        req["type_time"] = mt5.ORDER_TIME_SPECIFIED
        req["expiration"] = int(now + expiry_minutes * 60)
    req_info = {"quote": quote, "spread_pts": (t.ask - t.bid) / meta["point"], "meta": meta}
    return {"request": req, **req_info}


def place_pending(symbol: str, action: str, kind: str, lot: float, sl_distance: float, tp_distance: Optional[float],
                  expiry_minutes: float, s: Settings, comment: str = "ScalpForge", controls=None,
                  distance: Optional[float] = None, level: Optional[float] = None) -> dict:
    """Buy/sell limit or stop order with SL, TP and an expiry. Same risk guard as market orders. Never raises
    on refusal."""
    mt5 = connect()
    try:
        b = pending_request(mt5, symbol, action, kind, lot, sl_distance, tp_distance, expiry_minutes, s, comment,
                            distance, level)
    except ValueError as e:
        return {"success": False, "reason": str(e)}
    r = b["request"]
    refused = _guard(symbol, action, lot, r["price"], r["sl"], b["spread_pts"], b["meta"], s, comment, controls)
    if refused:
        return refused
    result = mt5.order_send(r)
    if result is None:
        return {"success": False, "reason": f"order_send failed: {mt5.last_error()}"}
    if result.retcode not in (TRADE_RETCODE_DONE, TRADE_RETCODE_PLACED):
        return {"success": False, "reason": f"Broker rejected: {result.retcode} {result.comment}"}
    return {"success": True, "ticket": result.order, "price": r["price"], "symbol": r["symbol"], "action": action.upper(),
            "kind": kind, "lots": float(lot), "sl": r["sl"], "tp": r["tp"] or None}


def cancel_order(ticket: int) -> bool:
    mt5 = connect()
    r = mt5.order_send({"action": mt5.TRADE_ACTION_REMOVE, "order": int(ticket)})
    return r is not None and r.retcode == TRADE_RETCODE_DONE


def place_order(symbol: str, action: str, lot: float, sl_distance: float,
                tp_distance: Optional[float], s: Settings, comment: str = "ScalpForge",
                controls=None) -> dict:
    """Market order with SL/TP measured from the live fill side. Never raises on refusal."""
    mt5 = connect()
    meta = symbol_meta(symbol, s)
    sym = meta["broker"]
    tick = mt5.symbol_info_tick(sym)
    if tick is None:
        return {"success": False, "reason": f"No price for {sym}"}
    action = action.upper()
    price = tick.ask if action == "BUY" else tick.bid
    sign = 1 if action == "BUY" else -1
    d = meta["digits"]
    sl = round(price - sign * sl_distance, d)
    tp = round(price + sign * tp_distance, d) if tp_distance else 0.0
    spread_pts = (tick.ask - tick.bid) / meta["point"]

    refused = _guard(symbol, action, lot, price, sl, spread_pts, meta, s, comment, controls)
    if refused:
        return refused

    result = mt5.order_send({
        "action": mt5.TRADE_ACTION_DEAL, "symbol": sym, "volume": float(lot),
        "type": mt5.ORDER_TYPE_BUY if action == "BUY" else mt5.ORDER_TYPE_SELL,
        "price": price, "sl": float(sl), "tp": float(tp), "deviation": DEVIATION_POINTS,
        "magic": s.magic, "comment": comment[:31], "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": _filling(mt5, meta["filling_mode"]),
    })
    if result is None:
        return {"success": False, "reason": f"order_send failed: {mt5.last_error()}"}
    if result.retcode != TRADE_RETCODE_DONE:
        return {"success": False, "reason": f"Broker rejected: {result.retcode} {result.comment}"}
    return {"success": True, "ticket": result.order, "price": result.price, "quote": price, "symbol": sym,
            "action": action, "lots": float(lot), "sl": sl, "tp": tp or None}


def close_position(p: dict, s: Settings, comment: str = "ScalpForge close") -> bool:
    mt5 = connect()
    meta = symbol_meta(p["our_symbol"], s)
    tick = mt5.symbol_info_tick(p["symbol"])
    if tick is None:
        return False
    is_buy = p["action"] == "BUY"
    r = mt5.order_send({
        "action": mt5.TRADE_ACTION_DEAL, "symbol": p["symbol"], "volume": p["lots"],
        "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY, "position": p["ticket"],
        "price": tick.bid if is_buy else tick.ask, "deviation": DEVIATION_POINTS,
        "magic": s.magic, "comment": comment[:31], "type_time": mt5.ORDER_TIME_GTC,
        "type_filling": _filling(mt5, meta["filling_mode"]),
    })
    return r is not None and r.retcode == TRADE_RETCODE_DONE


def close_all(s: Settings) -> dict:
    """Cancel every waiting ScalpForge order, then close every open position (magic number) at market."""
    closed, errors, cancelled = [], [], []
    for o in pending_orders(s):          # first, so none of them can fill while the positions are closing
        (cancelled if cancel_order(o["ticket"]) else errors).append(o["ticket"])
    for p in positions(s):
        (closed if close_position(p, s, "ScalpForge kill") else errors).append(p["ticket"])
    return {"closed": closed, "errors": errors, "cancelled": cancelled}


# ---------------------------------------------------------------- thread safety
# The bot thread and the dashboard's web threads both talk to MT5. The
# MetaTrader5 package is not built for calls from several threads at once, so
# every public function here runs under one lock (re-entrant, so functions that
# call each other are fine).
import functools  # noqa: E402
import threading  # noqa: E402

_LOCK = threading.RLock()


def _locked(fn):
    @functools.wraps(fn)
    def wrapper(*a, **kw):
        with _LOCK:
            return fn(*a, **kw)
    return wrapper


for _name in ("connect", "server_offset_hours", "symbol_meta", "tick", "rates", "account", "positions",
              "day_start_balance", "today_deals", "trades_today", "losing_trades_today", "closed_info", "place_order", "close_position",
              "close_all", "find_symbols", "pending_orders", "place_pending", "cancel_order"):
    if _name in globals():
        globals()[_name] = _locked(globals()[_name])
