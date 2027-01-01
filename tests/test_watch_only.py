"""Watch-only jobs: kept across dashboard saves, paper trades only, never an order."""
from collections import deque
from datetime import timedelta

from scalpforge import bot as botmod
from scalpforge import strategy_select as ss


def test_watch_list_survives_a_dashboard_save(tmp_path, monkeypatch):
    monkeypatch.setattr(ss, "PATH", str(tmp_path / "s.json"))
    monkeypatch.setattr(ss, "STATE_DIR", str(tmp_path))
    ss.save(["donchian_break:XAUUSD:M5"], watch=["ma_cross:GER40:M5", "ma_cross:US500.F:M5"])
    ss.save(["rsi2_trend:BTCUSD:M5"])
    assert ss.load_watch() == ["ma_cross:GER40:M5", "ma_cross:US500.F:M5"]


def make_bot(tmp_path, monkeypatch, quotes):
    monkeypatch.setattr(botmod, "STATE_DIR", str(tmp_path))
    b = botmod.Bot.__new__(botmod.Bot)
    b.events, b.settings = deque(maxlen=50), None
    sent = []
    monkeypatch.setattr(botmod.mt5_link, "place_order", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(botmod.mt5_link, "tick", lambda *a, **k: quotes.pop(0))
    return b, sent


def test_paper_trade_hits_target_and_counts_in_live_stats(tmp_path, monkeypatch):
    quotes = [{"bid": 100.0, "ask": 100.2}, {"bid": 103.0, "ask": 103.2}]
    b, sent = make_bot(tmp_path, monkeypatch, quotes)
    job = {"key": "ma_cross:GER40:M5", "symbol": "GER40", "tf": "M5"}
    b._paper_open(job, "BUY", 1.0, 2.0, {"digits": 1})          # entry 100.2, SL 99.2, TP 102.2
    b._paper_check()
    assert not sent
    ex = [e for e in b.events if e["kind"] == "paper_exit"]
    assert len(ex) == 1 and "take profit" in ex[0]["msg"] and ex[0]["r"] == 2.0
    st = b.live_stats()["ma_cross:GER40:M5"]
    assert st["orders"] == 1 and st["closed"] == 1 and st["win_pct"] == 100.0


def test_paper_stop_and_time_exit(tmp_path, monkeypatch):
    quotes = [{"bid": 100.0, "ask": 100.2}, {"bid": 99.95, "ask": 100.15}, {"bid": 100.0, "ask": 100.2},
              {"bid": 100.1, "ask": 100.3}]
    b, _ = make_bot(tmp_path, monkeypatch, quotes)
    job = {"key": "bb_revert:USA500:M5", "symbol": "USA500", "tf": "M5"}
    b._paper_open(job, "SELL", 0.1, 0.2, {"digits": 1})         # entry 100.0, stop 100.1 on the ask
    b._paper_check()
    assert [e for e in b.events if e["kind"] == "paper_exit"][0]["r"] == -1.0
    b._paper_open(job, "BUY", 5.0, 10.0, {"digits": 1})
    b.paper[job["key"]]["opened"] -= timedelta(hours=4)
    b._paper_check()
    assert "time exit" in b.events[0]["msg"]


def test_asia_range_paper_trade_exits_at_16_ny(tmp_path, monkeypatch):
    from zoneinfo import ZoneInfo
    b, _ = make_bot(tmp_path, monkeypatch, [{"bid": 100.0, "ask": 100.3}])
    job = {"key": "asia_range:XAUUSD:M5", "strategy": "asia_range", "symbol": "XAUUSD", "tf": "M5"}
    b._paper_open(job, "BUY", 2.0, 6.0, {"digits": 2})
    t = b.paper["asia_range:XAUUSD:M5"]
    ny = t["exit_at"].astimezone(ZoneInfo("America/New_York"))
    assert (ny.hour, ny.minute) == (16, 0) and t["exit_at"] > botmod._now()


def test_paper_trades_ignore_the_pip_target_and_spread_switch(tmp_path, monkeypatch):
    from types import SimpleNamespace as NS
    b, sent = make_bot(tmp_path, monkeypatch, [{"bid": 100.0, "ask": 100.2}])
    b.controls, b.settings = NS(tp_pips=50.0, ignore_spread=True), NS(trading_enabled=True)
    opened = []
    monkeypatch.setattr(b, "_paper_open", lambda job, action, sl, tp, meta, **k: opened.append(tp), raising=False)
    meta = {"spread": 20, "point": 0.01, "digits": 2}
    job = {"key": "ma_cross:UK100:M5", "symbol": "UK100", "tf": "M5", "watch": True, "params": {"spread_frac": 0.25}}
    b._enter(job, "BUY", 5.0, 10.0, meta, None, {})
    assert opened == [10.0] and not sent                  # the strategy's own target, not 50 "pips"
    b._enter(job, "BUY", 0.5, 1.0, meta, None, {})        # spread 0.2 > 25% of a 0.5 stop: skipped as tested
    assert opened == [10.0]
