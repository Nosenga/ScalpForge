"""Limit/stop orders: right side of the price, same risk guard, cancelled when they should be."""
from collections import deque
from datetime import timedelta
from types import SimpleNamespace as NS

import pytest

from scalpforge import bot as botmod
from scalpforge import controls as ctl
from scalpforge import mt5_link as ml
from scalpforge.config import Settings


class FakeMT5:
    ORDER_TYPE_BUY, ORDER_TYPE_SELL = 0, 1
    ORDER_TYPE_BUY_LIMIT, ORDER_TYPE_SELL_LIMIT, ORDER_TYPE_BUY_STOP, ORDER_TYPE_SELL_STOP = 2, 3, 4, 5
    TRADE_ACTION_PENDING, TRADE_ACTION_REMOVE = 5, 8
    ORDER_FILLING_RETURN, ORDER_TIME_GTC, ORDER_TIME_SPECIFIED = 2, 0, 2

    def __init__(self):
        self.sent = []

    def symbol_info_tick(self, sym):
        return NS(bid=100.0, ask=100.2)

    def symbol_info(self, sym):
        return NS(expiration_mode=15)

    def order_send(self, r):
        self.sent.append(r)
        return NS(retcode=10009, order=77, comment="ok")


@pytest.fixture
def mt5(monkeypatch):
    m = FakeMT5()
    monkeypatch.setattr(ml, "connect", lambda: m)
    monkeypatch.setattr(ml, "symbol_meta", lambda *a: {"broker": "XAUUSD", "point": 0.01, "digits": 2, "stops_level": 5})
    monkeypatch.setattr(ml, "account", lambda: {"trade_mode": m.mode, "balance": 1000.0, "equity": 1000.0})
    m.mode, m.waiting = "DEMO", []
    monkeypatch.setattr(ml, "positions", lambda s: [])
    monkeypatch.setattr(ml, "pending_orders", lambda s: m.waiting)
    monkeypatch.setattr(ml, "day_start_balance", lambda *a: 1000.0)
    monkeypatch.setattr(ml, "trades_today", lambda s: 0)
    monkeypatch.setattr(ml, "losing_trades_today", lambda s: 0)
    monkeypatch.setattr(ml, "server_offset_hours", lambda s: 2)
    monkeypatch.setattr(ml.risk_guard, "kill_switch_on", lambda: False)
    return m


def S():
    s = Settings()
    s.trading_enabled, s.allowed_symbols, s.max_lot, s.max_positions = True, ["XAUUSD"], 0.01, 3
    s.max_spread_points = {}
    s.max_spread_sl_frac = 0.25
    return s


@pytest.mark.parametrize("action,kind,typ,price,sl,tp", [
    ("BUY", "limit", 2, 99.2, 97.2, 103.2), ("SELL", "limit", 3, 101.0, 103.0, 97.0),
    ("BUY", "stop", 4, 101.2, 99.2, 105.2), ("SELL", "stop", 5, 99.0, 101.0, 95.0)])
def test_four_order_types(mt5, action, kind, typ, price, sl, tp):
    r = ml.place_pending("XAUUSD", action, kind, 0.01, 2.0, 4.0, 60, S(), distance=1.0)
    assert r["success"]
    q = mt5.sent[0]
    assert (q["action"], q["type"], q["price"], q["sl"], q["tp"]) == (5, typ, price, sl, tp)
    assert q["type_time"] == 2 and q["expiration"] > 0


def test_buy_stop_at_a_chart_level_adds_the_spread(mt5):
    assert ml.place_pending("XAUUSD", "BUY", "stop", 0.01, 2.0, 4.0, 5, S(), level=101.0)["price"] == 101.2
    assert ml.place_pending("XAUUSD", "SELL", "stop", 0.01, 2.0, 4.0, 5, S(), level=99.0)["price"] == 99.0
    assert not ml.place_pending("XAUUSD", "BUY", "stop", 0.01, 2.0, 4.0, 5, S(), level=99.0)["success"]      # already past


def test_pending_orders_go_through_the_risk_guard(mt5):
    mt5.mode = "REAL"
    r = ml.place_pending("XAUUSD", "BUY", "limit", 0.01, 2.0, 4.0, 60, S(), distance=1.0)
    assert not r["success"] and "DEMO" in r["reason"] and not mt5.sent
    mt5.mode = "DEMO"
    mt5.waiting = [{"our_symbol": "XAUUSD", "comment": "SF DONCH M5"}]
    r = ml.place_pending("XAUUSD", "BUY", "limit", 0.01, 2.0, 4.0, 60, S(), comment="SF DONCH M5", distance=1.0)
    assert not r["success"] and "already open" in r["reason"]
    s = S()
    s.max_positions = 1
    assert not ml.place_pending("XAUUSD", "BUY", "limit", 0.01, 2.0, 4.0, 60, s, comment="SF RSI2 M5", distance=1.0)["success"]
    assert not mt5.sent


def make_bot(tmp_path, monkeypatch, waiting):
    monkeypatch.setattr(botmod, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(botmod, "kill_switch_on", lambda: False)
    b = botmod.Bot.__new__(botmod.Bot)
    b.events, b.settings, b.open_pos, b.pendings = deque(maxlen=50), None, {}, {}
    b.controls = ctl.Controls(entry_type="limit")
    b.jobs = [{"key": "donchian_break:XAUUSD:M5", "strategy": "donchian_break", "tf": "M5"}]
    b.tg = NS(send=lambda *a, **kw: None)
    cancelled = []
    monkeypatch.setattr(botmod.mt5_link, "pending_orders", lambda s: waiting)
    monkeypatch.setattr(botmod.mt5_link, "cancel_order", lambda t: cancelled.append(t) or True)
    monkeypatch.setattr(botmod.mt5_link, "closed_info", lambda t: {})
    return b, cancelled


def order(t=7, **kw):
    return {"ticket": t, "job": "donchian_break:XAUUSD:M5", "action": "BUY", "kind": "limit", "entry": 99.0, "sl": 97.0, "tp": 103.0,
            "lots": 0.01, "digits": 2, "our_symbol": "XAUUSD", "comment": "SF DONCH M5",
            "until": botmod._now() + timedelta(minutes=30), **kw}


def test_fill_is_logged_with_slippage(tmp_path, monkeypatch):
    b, cancelled = make_bot(tmp_path, monkeypatch, [])
    b.pendings = {7: order()}
    b.open_pos = {7: {"entry": 99.1, "sl": 97.0, "tp": 103.0}}
    b._pending_check()
    assert b.events[0]["kind"] == "order" and b.events[0]["slip"] == 0.1 and not b.pendings and not cancelled


def test_unwanted_orders_are_cancelled(tmp_path, monkeypatch):
    for change in ("ok", "expired", "strategy off", "market", "restart", "kill"):
        b, cancelled = make_bot(tmp_path, monkeypatch, [order()])
        b.pendings = {} if change == "restart" else {7: order(**({"until": botmod._now()} if change == "expired" else {}))}
        if change == "strategy off":
            b.jobs = []
        if change == "market":
            b.controls.entry_type = "market"
        if change == "kill":
            monkeypatch.setattr(botmod, "kill_switch_on", lambda: True)
        b._pending_check()
        assert cancelled == ([] if change == "ok" else [7]), change


def test_entry_settings_are_validated():
    base = {"lot": 0.01, "lot_cap": 0.01, "max_open": 1, "max_trades_day": 5, "tp_pips": 0}
    assert ctl.validate(base, S()).entry_type == "market"
    assert ctl.validate({**base, "entry_type": "stop", "entry_atr": 0.25, "entry_expiry": 3}, S()).entry_expiry == 3
    for bad in ({"entry_type": "x"}, {"entry_atr": 0}, {"entry_atr": 9}, {"entry_expiry": 0}):
        with pytest.raises(ValueError):
            ctl.validate({**base, **bad}, S())
