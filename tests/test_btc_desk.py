"""Tests for strategies/btc_desk.py: agents, paper book, replay after a gap, verdict rule, and that it can't send orders."""

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from scalpforge.config import Settings
from strategies import ai_desk as ad
from strategies import btc_desk as bd

META = {"point": 0.01, "tick_size": 0.01, "tick_value": 0.01, "volume_step": 0.01, "volume_min": 0.01}
COST = {"spread_factor": 1.0, "slip": 5.0, "swap_long": -10.0, "swap_short": -5.0}
T0 = pd.Timestamp("2026-12-01")                          # a Tuesday


class Market:
    """Fake Binance + HFM: hourly closes from a function of the hour number; 5-minute candles in between."""

    def __init__(self, price, start="2026-09-01", days=130, buyers=0.6):
        self.h = pd.date_range(start, periods=days * 24, freq="1h")
        self.close = np.array([price(t) for t in self.h], float)
        self.open = np.r_[self.close[0], self.close[:-1]]
        self.buyers, self.now, self.funding, self.down = buyers, None, 0.0001, False

    def frame(self, rule):
        d = pd.DataFrame({"o": self.open, "h": np.maximum(self.open, self.close) + 10,
                          "l": np.minimum(self.open, self.close) - 10, "c": self.close, "v": 100.0}, index=self.h)
        return d.resample(rule).agg({"o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"})

    def get(self, url):
        if self.down:
            raise OSError("offline")
        if "fundingRate" in url:
            t = pd.date_range(self.h[0], self.now, freq="8h")
            vals = [0.0001 + 1e-7 * (i % 50) for i in range(len(t) - 1)] + [self.funding]
            return [{"fundingTime": int(x.timestamp() * 1000), "fundingRate": str(v)} for x, v in zip(t, vals)]
        tf = url.split("interval=")[1].split("&")[0]
        d = self.frame({"1h": "1h", "4h": "4h", "1d": "1D"}[tf])
        d = d[d.index <= self.now].tail(1000)
        ms = (d.index - pd.Timestamp(0)) // pd.Timedelta("1ms")
        return [[t, o, h, lo, c, v, 0, 0, 0, v * self.buyers, 0, 0]
                for t, o, h, lo, c, v in zip(ms, d["o"], d["h"], d["l"], d["c"], d["v"])]

    def m5(self, *a, **k):
        t = pd.date_range(end=self.now.floor("5min"), periods=a[2], freq="5min")
        i = (t.floor("h") - self.h[0]) // pd.Timedelta("1h")
        f = np.asarray((t - t.floor("h")) / pd.Timedelta("1h"))
        o = self.open[i] + (self.close[i] - self.open[i]) * f
        c = self.open[i] + (self.close[i] - self.open[i]) * (f + 1 / 12)
        return pd.DataFrame({"time": t, "open": o, "high": np.maximum(o, c), "low": np.minimum(o, c), "close": c,
                             "volume": 1, "spread": 4000})


class Bot:
    def __init__(self):
        self.settings = Settings(trading_enabled=True, max_lot=0.05)
        self.events = []

    def log(self, kind, msg, **kw):
        self.events.append({"kind": kind, "msg": msg, **kw})


@pytest.fixture
def desk(tmp_path, monkeypatch):
    from scalpforge import mt5_link

    def make(market, start, **cfg):
        monkeypatch.setattr(mt5_link, "rates", market.m5)
        monkeypatch.setattr(mt5_link, "symbol_meta", lambda *a: META)
        monkeypatch.setattr(mt5_link, "account", lambda: {"trade_mode": "DEMO", "balance": 1650, "equity": 1650})
        for name in ("place_order", "place_pending"):                      # any order attempt fails the test
            monkeypatch.setattr(mt5_link, name, lambda *a, **k: pytest.fail("btc desk tried to send an order"))
        r = ad.AIDeskRunner(Bot(), ad.DeskConfig(mode=cfg.pop("mode", "paper"), symbols=("BTCUSD",), btc="new", **cfg),
                            state_dir=str(tmp_path))
        r.btc.get, r.btc.cost = market.get, COST
        run(r.btc, market, start)
        return r
    return make


def run(btc, market, t):
    market.now = pd.Timestamp(t)
    btc._next = datetime.min.replace(tzinfo=timezone.utc)
    return btc.step((market.now + pd.Timedelta("5s")).tz_localize("UTC").to_pydatetime())


def breakout(t):                                         # slow rise, quiet, then a jump on 1 Dec and on upwards
    base = 50000 + (t - pd.Timestamp("2026-09-01")) / pd.Timedelta("1h") * 0.5 + 60 * np.sin(t.dayofyear * 24 + t.hour)
    return base + (0 if t < T0 else 800 + 60 * ((t - T0) / pd.Timedelta("1h")))


def test_breakout_opens_both_desks_and_target_closes_swing(desk):
    m = Market(breakout)
    r = desk(m, T0)
    assert r.symbols == () and set(r.btc.names) == set(bd.DESKS)
    for h in range(1, 9):
        run(r.btc, m, T0 + pd.Timedelta(hours=h))
    o = r.btc.state["btc swing full"]["open"]
    assert o["side"] == 1 and o["sl"] == pytest.approx(o["entry"] - o["risk"]) and o["tp"] == pytest.approx(o["entry"] + 3 * o["risk"])
    assert r.btc.state["btc day full"]["open"]["tp"] is None
    votes = {a.agent: a.verdict for a in r.btc.last["BTCUSD btc swing full"]["results"]}
    assert votes["scan"] == ad.ABSTAIN                   # holding
    for h in range(9, 120):
        run(r.btc, m, T0 + pd.Timedelta(hours=h))
    ex = [e for e in r.bot.events if e["kind"] == "paper_exit" and e["job"] == bd.KEYS["btc swing full"]]
    assert ex and "take profit" in ex[0]["msg"] and ex[0]["r_gross"] == pytest.approx(3.0, abs=1e-3)
    assert ex[0]["r"] == pytest.approx(ex[0]["r_gross"] - ex[0]["cost_r"], abs=1e-3) and ex[0]["cost_r"] > 0
    st = r.status()
    assert "BTCUSD btc swing full" in st["desks"] and st["symbols"] == ["BTCUSD"]
    json.dumps(st, default=str)


def test_gap_replay_gives_the_same_trades_as_running_all_the_time(tmp_path, desk):
    a, b = Market(breakout), Market(breakout)
    live = desk(a, T0)
    for i in range(1, 4 * 24 * 4):
        run(live.btc, a, T0 + pd.Timedelta(minutes=15 * i))
    end = a.now
    pick = lambda r: [(e["job"], e["msg"].replace(" (replayed: ScalpForge was off)", ""), e.get("r"))  # noqa: E731
                      for e in r.bot.events if e["kind"].startswith("paper")]
    (tmp_path / "btc_desk.json").unlink()
    off = desk(b, T0)
    off2 = desk(b, T0 + pd.Timedelta("1h"))              # restarted from the saved file
    run(off2.btc, b, end)                                # then off for 4 days
    assert sorted(map(str, pick(off) + pick(off2))) == sorted(map(str, pick(live))) and len(pick(live)) >= 4


def row(**k):
    return type("R", (), {"time": T0, "end": T0 + pd.Timedelta("4h"), "close": 51000.0, "hi": 50900.0, "lo": 49000.0,
                          "atr": 300.0, "flow": 50.0, **k})()


def votes(r, daily_close=50000.0, rate=0.0001, full=True, spread=50.0):
    days = pd.date_range(end=T0, periods=60, freq="1D")
    daily = pd.DataFrame({"end": days, "close": np.r_[np.full(59, 50000.0), daily_close]})
    f = pd.Series(np.r_[np.linspace(0.00005, 0.00015, 299), rate], index=pd.date_range(end=T0, periods=300, freq="8h"))
    d = bd.decide(r, full, daily, f, spread, {"balance": 1650}, META, 0.05, 1.0)
    return {a.agent: a.verdict for a in d["results"]}, d


def test_each_agent_can_block():
    assert votes(row(), 50500)[1]["order"]["action"] == "BUY"
    assert votes(row(flow=-5.0), 50500)[0]["flow"] == ad.VETO
    assert votes(row(), 50500, rate=0.01)[0]["crowd"] == ad.VETO                       # crowded longs
    assert votes(row(), 49500)[0]["vet"] == ad.VETO                                    # below the 50-day average
    assert votes(row(end=pd.Timestamp("2026-12-05 04:00")), 50500)[0]["risk"] == ad.VETO   # Saturday
    assert votes(row(), 50500, spread=200)[0]["risk"] == ad.VETO
    for bad in ((row(flow=-5.0), 50500), (row(), 49500)):
        assert votes(*bad)[1]["order"] is None
    core = votes(row(flow=-5.0), 49500, rate=0.01, full=False)[1]
    assert core["order"]["action"] == "BUY"                                            # core ignores those agents
    s = row(close=48900.0, flow=-5.0)
    assert votes(s, 49500)[1]["order"]["action"] == "SELL" and votes(s, 49500, rate=-0.01)[0]["crowd"] == ad.VETO


def test_stop_before_target_and_gap_fill():
    t = pd.date_range(T0, periods=2, freq="5min")
    m5 = pd.DataFrame({"time": t, "open": [100, 80.0], "high": [101, 140], "low": [99, 70], "close": [100, 100], "spread": 0})
    x = bd.scan_exit({"side": 1, "checked": str(T0), "sl": 90.0, "tp": 130.0}, m5, T0 + pd.Timedelta("1h"))
    assert x["why"] == "stop loss" and x["price"] == 80.0


def test_swap_and_slippage_are_charged():
    t = {"side": 1, "entry": 100.0, "risk": 100.0, "spread": 4.0, "opened": str(T0)}
    x = bd.settle(t, {"time": T0 + pd.Timedelta("2D"), "price": 200.0}, COST)
    assert x["gross"] == 1.0 and x["cost"] == pytest.approx((4 + 10 + 20) / 100)


def test_offline_is_reported_once_and_keeps_the_trade(desk):
    m = Market(breakout)
    r = desk(m, T0)
    for h in range(1, 5):
        run(r.btc, m, T0 + pd.Timedelta(hours=h))
    before = dict(r.btc.state["btc day full"])
    m.down, m.now = True, m.now + pd.Timedelta("1h")
    with pytest.raises(RuntimeError):
        run(r.btc, m, m.now)
    assert r.btc.state["btc day full"] == before
    r.btc._next = datetime.min.replace(tzinfo=timezone.utc)
    r.tick(), r.tick()
    assert sum("Binance" in e["msg"] for e in r.bot.events) == 1


def test_verdict_counts_trades():
    res = lambda n, r: [{"time": "2026-12-01", "r": r + (0.5 if i % 2 else -0.5)} for i in range(n)]  # noqa: E731
    assert bd.verdict(res(10, -1), None)["status"] == "collecting"
    assert bd.verdict(res(40, -0.1), None)["status"] == "kill"
    assert bd.verdict(res(40, 0.2), None)["status"] == "collecting"
    assert bd.verdict(res(100, 0.2), None)["status"] == "pass"


def test_setting_picks_old_new_or_off(tmp_path, monkeypatch):
    monkeypatch.setenv("AI_DESK_SYMBOLS", "XAUUSD,BTCUSD")
    monkeypatch.delenv("AI_DESK_BTC", raising=False)
    assert ad.DeskConfig.from_env().btc == "new"
    mk = lambda b: ad.AIDeskRunner(Bot(), ad.DeskConfig(mode="demo", symbols=("XAUUSD", "BTCUSD"), btc=b), state_dir=str(tmp_path))  # noqa: E731
    assert mk("old").symbols == ("XAUUSD", "BTCUSD") and mk("old").btc is None
    assert mk("new").symbols == ("XAUUSD",) and mk("new").btc is not None
    assert mk("off").symbols == ("XAUUSD",) and mk("off").btc is None


def test_module_has_no_order_calls():
    src = open(bd.__file__, encoding="utf-8").read()
    assert not any(x in src for x in ("place_order", "place_pending", "order_send"))
