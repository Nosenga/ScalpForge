"""Enter-on-touch breakout (donchian_touch): levels, signal, side-by-side positions, live stats."""
import json

import numpy as np
import pandas as pd

from scalpforge import bot as botmod
from scalpforge import strategy_select as ss
from scalpforge.config import Settings
from scalpforge.risk_guard import check_order
from scalpforge.strategies import touch_levels, touch_signal


def candles(n=300, seed=1):
    rng = np.random.default_rng(seed)
    c = 2000 + np.cumsum(rng.normal(0, 1, n))
    return pd.DataFrame({"time": pd.date_range("2026-12-01", periods=n, freq="5min"),
                         "open": c, "high": c + 1, "low": c - 1, "close": c, "spread": 30})


def test_levels_use_only_closed_candles():
    done = candles()
    lv = touch_levels(done)
    assert lv["up"] == done["high"].iloc[-20:].max() and lv["dn"] == done["low"].iloc[-20:].min()


def test_signal_only_fires_past_an_armed_level():
    """If the forming candle then CLOSES beyond the level, donchian_break agrees on the side
    whenever its conditions (armed from the previous candle) still hold."""
    done = candles(seed=3)
    lv = touch_levels(done)
    lv.update(armed_up=True, armed_dn=True)
    assert touch_signal(lv, lv["up"] + 0.5) == 1
    assert touch_signal(lv, lv["dn"] - 0.5) == -1
    assert touch_signal(lv, (lv["up"] + lv["dn"]) / 2) == 0
    lv.update(armed_up=False)
    assert touch_signal(lv, lv["up"] + 0.5) == 0          # not armed: no entry


def test_two_strategies_can_hold_the_same_symbol_side_by_side():
    s = Settings(trading_enabled=True, max_lot=0.01, max_positions=3, allowed_symbols=["XAUUSD"])
    acc = {"trade_mode": "DEMO", "balance": 1000.0, "equity": 1000.0}
    base = dict(symbol="XAUUSD", action="BUY", lot=0.01, price=2000.0, stop_loss=1990.0, spread_points=30,
                point=0.01, account=acc, day_start_balance=1000.0, settings=s, kill_on=False)
    held = [{"our_symbol": "XAUUSD", "comment": "SF DONCH M5"}]
    assert check_order(open_positions=held, tag="SF DTOUCH M5", **base)       # other strategy: allowed
    assert not check_order(open_positions=held, tag="SF DONCH M5", **base)    # same strategy: refused
    assert not check_order(open_positions=held, **base)                       # no tag: old rule
    s.max_positions = 1
    assert not check_order(open_positions=held, tag="SF DTOUCH M5", **base)   # max positions still applies


def test_touch_strategy_is_selectable_and_listed():
    s = Settings(allowed_symbols=["XAUUSD"])
    assert ss.validate(["donchian_touch:XAUUSD:M5"], s) == ["donchian_touch:XAUUSD:M5"]
    card = next(c for c in ss.catalog([], s) if c["name"] == "donchian_touch")
    assert card["combos"][0]["avg_r"] == 0.057 and card["combos"][0]["verdict"] == "positive, not proven"


def test_live_stats_per_job(tmp_path, monkeypatch):
    monkeypatch.setattr(botmod, "STATE_DIR", str(tmp_path))
    ev = [{"kind": "order", "job": "donchian_touch:XAUUSD:M5", "slip": 0.05},
          {"kind": "order", "job": "donchian_touch:XAUUSD:M5", "slip": 0.15},
          {"kind": "exit", "job": "donchian_touch:XAUUSD:M5", "r": 2.0},
          {"kind": "exit", "job": "donchian_touch:XAUUSD:M5", "r": -1.0},
          {"kind": "exit", "job": "donchian_break:XAUUSD:M5", "r": -1.0},
          {"kind": "info", "msg": "no job"}]
    (tmp_path / "events.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\nnot json\n", encoding="utf-8")
    b = botmod.Bot.__new__(botmod.Bot)
    st = b.live_stats()
    t = st["donchian_touch:XAUUSD:M5"]
    assert (t["orders"], t["closed"], t["win_pct"], t["avg_r"], t["avg_slip"]) == (2, 2, 50.0, 0.5, 0.1)
    assert st["donchian_break:XAUUSD:M5"]["avg_r"] == -1.0


def test_tags_are_distinct():
    tags = {botmod.Bot._tag({"strategy": k, "tf": "M5"}) for k in botmod.Bot.SHORT}
    assert len(tags) == len(botmod.Bot.SHORT)
    assert not any(a != b and a.startswith(b) for a in tags for b in tags)   # no tag is a prefix of another


def test_run_touch_acts_once_per_candle_and_respects_trading_off(monkeypatch, tmp_path):
    monkeypatch.setattr(botmod, "STATE_DIR", str(tmp_path))
    from scalpforge import controls as ctl
    b = botmod.Bot.__new__(botmod.Bot)
    b.settings = Settings(trading_enabled=False, allowed_symbols=["XAUUSD"])
    b.controls, b.last_bar, b.touch_fired, b.last_eval, b.ml = ctl.Controls(), {}, {}, {}, None
    from collections import deque
    b.events = deque(maxlen=50)
    df = candles(); df["time"] = pd.date_range("2026-12-01", periods=len(df), freq="5min", tz="UTC")
    sent = []
    monkeypatch.setattr(botmod.mt5_link, "rates", lambda *a, **k: df)
    monkeypatch.setattr(botmod.mt5_link, "symbol_meta", lambda *a, **k: {"point": 0.01, "digits": 2, "spread": 30})
    monkeypatch.setattr(botmod.mt5_link, "place_order", lambda *a, **k: sent.append(a) or {"success": True})
    monkeypatch.setattr(botmod, "touch_levels", lambda done: {"up": 2100.0, "dn": 1900.0, "atr": 4.0,
                                                               "armed_up": True, "armed_dn": True, "hot": True})
    monkeypatch.setattr(botmod.mt5_link, "tick", lambda *a, **k: {"bid": 2100.5, "ask": 2100.8, "time": 0})
    job = {"key": "donchian_touch:XAUUSD:M5", "strategy": "donchian_touch", "symbol": "XAUUSD", "tf": "M5",
           "params": {"sl_atr": 2.5, "rr": 2.0, "spread_frac": 0.1, "session": "all"}}
    b._run_touch(job)                       # first look: never acts on the candle it started in
    assert not b.events
    df["time"] = df["time"] + pd.Timedelta(minutes=5)          # next candle forming
    b._run_touch(job)
    b._run_touch(job)                       # same candle again: no second decision
    watches = [e for e in b.events if e["kind"] == "watch"]
    assert len(watches) == 1 and "would BUY" in watches[0]["msg"] and "SL 10" in watches[0]["msg"]
    assert not sent                         # trading off: nothing sent
