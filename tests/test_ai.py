"""AI helpers: all optional, advisory, and harmless without a key."""
import json
from datetime import datetime, timezone

from scalpforge import ai


CAL = [{"title": "CPI m/m", "country": "USD", "date": "2027-01-13T08:30:00-05:00", "impact": "High"},
       {"title": "German ZEW", "country": "EUR", "date": "2027-01-13T05:00:00-05:00", "impact": "High"},
       {"title": "Minor", "country": "USD", "date": "2027-01-13T09:00:00-05:00", "impact": "Low"}]


def test_news_sit_out_by_currency(tmp_path, monkeypatch):
    monkeypatch.setattr(ai, "CAL_PATH", str(tmp_path / "cal.json"))
    monkeypatch.setattr(ai, "STATE_DIR", str(tmp_path))
    n = ai.News(fetch=lambda: CAL)
    n.refresh(force=True)
    at = lambda h, m: datetime(2027, 1, 13, h, m, tzinfo=timezone.utc)  # noqa: E731
    assert "CPI" in n.blocked("XAUUSD", at(13, 10))        # 08:30 NY = 13:30 UTC, 20 min before
    assert n.blocked("XAUUSD", at(14, 5)) is None          # 35 min after
    assert n.blocked("XAUUSD", at(10, 0)) is None and "ZEW" in n.blocked("GER40", at(10, 0))
    assert len(n.events) == 2                              # only high impact kept
    broken = ai.News(fetch=lambda: 1 / 0)                  # offline: keeps the saved copy, says so
    broken.refresh(force=True)
    assert broken.events and "not loaded" in broken.error


def test_llm_is_off_without_a_key(monkeypatch):
    monkeypatch.delenv("AI_DESK_LLM_KEY", raising=False)
    assert ai.llm("hi", poster=lambda b: 1 / 0) is None
    assert ai.pre_trade("x", "", "BUY", [], [], poster=lambda b: 1 / 0) is None


def test_pre_trade_parses_json_and_rejects_junk(monkeypatch):
    monkeypatch.setenv("AI_DESK_LLM_KEY", "test")
    c = [{"time": "01-13 13:00", "open": 1, "high": 2, "low": 0.5, "close": 1.5}]
    reply = lambda txt: (lambda b: {"choices": [{"message": {"content": txt}}]})  # noqa: E731
    assert ai.pre_trade("k", "about", "BUY", c, [], reply('ok {"verdict": "skip", "why": "news soon"}')) == \
        {"verdict": "skip", "why": "news soon"}
    assert ai.pre_trade("k", "about", "BUY", c, [], reply("maybe")) is None
    assert ai.pre_trade("k", "about", "BUY", c, [], reply('{"verdict": "yolo"}')) is None


def test_journal_numbers_without_ai(tmp_path, monkeypatch):
    monkeypatch.setattr(ai, "JOURNAL_DIR", str(tmp_path))
    monkeypatch.delenv("AI_DESK_LLM_KEY", raising=False)
    now = datetime(2027, 1, 13, 19, 0, tzinfo=timezone.utc)
    ev = [{"time": "2027-01-13T10:00:00+00:00", "kind": "paper_exit", "job": "a", "r": 1.5},
          {"time": "2027-01-13T11:00:00+00:00", "kind": "exit", "job": "b", "r": -1.0, "profit": -20},
          {"time": "2027-01-11T11:00:00+00:00", "kind": "exit", "job": "b", "r": -1.0},      # older than 24 h
          {"time": "2027-01-13T12:00:00+00:00", "kind": "skip", "msg": "x"}]
    text = ai.write_journal(ev, now)
    assert "Real demo trades closed: 1 (0 won), -1.00R, -20.00" in text and "Paper trades closed: 1 (1 won)" in text
    assert "No AI review" in text and ai.latest_journal()["day"] == "2027-01-13"
