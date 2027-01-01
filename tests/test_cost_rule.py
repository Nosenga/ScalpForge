"""Jan 2027 cost changes: cost rule, costs in the results, gold evening paper job."""
import json
from collections import deque
from datetime import datetime, timezone
from types import SimpleNamespace as NS

import pytest

from scalpforge import bot as botmod
from scalpforge import gold_evening as ge
from scalpforge import strategy_select as ss


def make_bot(tmp_path, monkeypatch, frac=0.10):
    monkeypatch.setattr(botmod, "STATE_DIR", str(tmp_path))
    b = botmod.Bot.__new__(botmod.Bot)
    b.events = deque(maxlen=50)
    b.settings = NS(trading_enabled=False, max_cost_sl_frac=frac)
    b.controls = NS(tp_pips=0, ignore_spread=True)
    b._cost_model = {"XAUUSD": {"slip": 0.25}}
    b.log_lines = []
    monkeypatch.setattr(b, "log", lambda kind, msg, **k: b.log_lines.append((kind, msg, k)), raising=False)
    monkeypatch.setattr(botmod.mt5_link, "place_order", lambda *a, **k: pytest.fail("order sent"))
    monkeypatch.setattr(botmod, "kill_switch_on", lambda: False)
    return b


JOB = {"key": "donchian_touch:XAUUSD:M5", "symbol": "XAUUSD", "tf": "M5", "params": {"spread_frac": 1.0}}
META = {"spread": 30, "point": 0.01, "digits": 2}          # spread 0.30, + 2 x 0.25 slippage = 0.80


def test_cost_rule_refuses_even_with_ignore_spread(tmp_path, monkeypatch):
    b = make_bot(tmp_path, monkeypatch)
    b._enter(JOB, "BUY", 5.0, 10.0, META, None, {})             # 0.80 / 5 = 16% > 10%
    assert b.log_lines[-1][0] == "skip" and "16%" in b.log_lines[-1][1]
    b._enter(JOB, "BUY", 10.0, 20.0, META, None, {})            # 8%: passes the rule (then trading is off)
    assert b.log_lines[-1][0] == "watch"


def test_cost_rule_off_and_unmeasured_symbol(tmp_path, monkeypatch):
    b = make_bot(tmp_path, monkeypatch, frac=0)
    b._enter(JOB, "BUY", 1.0, 2.0, META, None, {})
    assert b.log_lines[-1][0] == "watch"
    b = make_bot(tmp_path, monkeypatch)
    job = {**JOB, "symbol": "UK100", "key": "ma_cross:UK100:M5", "watch": True}
    b._enter(job, "BUY", 1.0, 2.0, META, None, {})
    assert "spread only" in b.log_lines[-1][1]


def test_paper_exit_logs_costs_and_stats_show_them(tmp_path, monkeypatch):
    b = make_bot(tmp_path, monkeypatch)
    quotes = [{"bid": 100.0, "ask": 100.3}, {"bid": 110.5, "ask": 110.8}]
    monkeypatch.setattr(botmod.mt5_link, "tick", lambda *a, **k: quotes.pop(0))
    job = {**JOB, "watch": True}
    b._enter(job, "BUY", 10.0, 10.0, META, None, {})
    b._paper_check()
    kind, msg, k = b.log_lines[-1]
    assert kind == "paper_exit" and k["r"] == pytest.approx(1 - 0.05) and k["r_gross"] == pytest.approx(1.03)
    events = [{"kind": "paper_exit", "job": "x", "r": k["r"], "r_gross": k["r_gross"], "cost_r": k["cost_r"]},
              {"kind": "exit", "job": "x", "r": -1.0},                       # old trade: no stored cost
              {"kind": "order", "job": "y", "ticket": 7, "cost_r": 0.1}, {"kind": "exit", "job": "y", "ticket": 7, "r": -1.0}]
    (tmp_path / "events.jsonl").write_text("\n".join(map(json.dumps, events)))
    st = b.live_stats()
    assert st["x"]["closed"] == 2 and st["x"]["costed_trades"] == 1 and st["x"]["avg_r_gross"] == pytest.approx(1.03)
    assert st["x"]["need_win_pct"] == pytest.approx(51.3, abs=0.1) and st["x"]["verdict"] is None
    assert st["y"]["avg_r_gross"] == pytest.approx(-0.9) and st["y"]["cost_pct_stop"] == 10.0


def test_gold_evening_is_paper_only_and_times_in_new_york(tmp_path, monkeypatch):
    monkeypatch.setattr(ge, "PATH", str(tmp_path / "g.json"))
    monkeypatch.setattr(ge, "STATE_DIR", str(tmp_path))
    logs = []
    g = ge.GoldEvening(NS(settings=None, log=lambda *a, **k: logs.append(a)))
    g.slip = 0.2
    q = {"bid": 2000.0, "ask": 2000.3}
    g.step(datetime(2027, 1, 4, 23, 10, tzinfo=timezone.utc), q)   # Monday 18:10 NY (winter, UTC-5): too early
    assert g.d["open"] is None
    g.step(datetime(2027, 1, 4, 23, 16, tzinfo=timezone.utc), q)   # 18:16 NY: buy at ask + slip
    assert g.d["open"]["entry"] == 2000.5
    g.step(datetime(2027, 1, 5, 1, 59, tzinfo=timezone.utc), q)
    assert g.d["open"]
    g.step(datetime(2027, 1, 5, 2, 1, tzinfo=timezone.utc), {"bid": 2004.0, "ask": 2004.3})
    n = g.d["nights"][0]
    assert n["exit"] == 2003.8 and n["net_pct"] == pytest.approx(100 * 3.3 / 2000.5, abs=1e-4)
    g.step(datetime(2027, 1, 8, 23, 20, tzinfo=timezone.utc), q)   # Friday evening: no trade
    assert g.d["open"] is None
    g.step(datetime(2027, 1, 6, 0, 0, tzinfo=timezone.utc), q)     # Tue 19:00 NY: too late, skipped
    assert g.d["open"] is None and g.d["skipped"] == 1
    assert "Too early" in g.status()["verdict"]
    assert not hasattr(ge, "mt5_link") or not hasattr(ge, "place_order")
    assert ss.parse("gold_evening:XAUUSD:M5") is None              # can't be put on the trading list


def test_relaxed_mode_paper_trades_what_strict_skips(tmp_path, monkeypatch):
    b = make_bot(tmp_path, monkeypatch)
    monkeypatch.setattr(botmod.mt5_link, "tick", lambda *a, **k: {"bid": 100.0, "ask": 100.3})
    b._enter(JOB, "BUY", 5.0, 10.0, META, None, {})              # strict: skipped, nothing opened
    assert not getattr(b, "paper", {})
    b.controls.filter_mode = "relaxed"
    b._enter(JOB, "BUY", 5.0, 10.0, META, None, {})              # relaxed: paper trade, still no order
    t = b.paper["donchian_touch:XAUUSD:M5 relaxed"]
    assert t["tp"] == pytest.approx(110.3) and t["costs"]["rule"] == "cost limit"


def test_filter_mode_validation():
    from scalpforge import controls as ctl
    s = NS(max_lot=0.01, max_positions=2)
    ok = {"lot": 0.01, "lot_cap": 0.01, "max_open": 1, "max_trades_day": 5, "tp_pips": 0}
    assert ctl.validate({**ok, "filter_mode": "relaxed"}, s).filter_mode == "relaxed"
    assert ctl.validate(ok, s).filter_mode == "strict"
    with pytest.raises(ValueError):
        ctl.validate({**ok, "filter_mode": "yolo"}, s)


def test_news_sit_out_skips_and_ai_opinion_is_scored(tmp_path, monkeypatch):
    b = make_bot(tmp_path, monkeypatch, frac=0)
    b.ai = NS(news=NS(blocked=lambda sym: "USD CPI at 13:30 UTC"), ask=lambda *a: None)
    b._enter(JOB, "BUY", 10.0, 20.0, META, None, {})
    assert b.log_lines[-1][0] == "skip" and "news" in b.log_lines[-1][1]
    ev = [{"kind": "paper_exit", "job": "a", "r": 1.0, "ai": "take"}, {"kind": "paper_exit", "job": "b", "r": -1.0, "ai": "skip"},
          {"kind": "paper_exit", "job": "c", "r": -1.0, "ai": "skip"}]
    (tmp_path / "events.jsonl").write_text("\n".join(map(json.dumps, ev)))
    st = b.live_stats()
    assert st["AI said skip (all jobs)"]["closed"] == 2 and st["AI said take (all jobs)"]["avg_r"] == 1.0
