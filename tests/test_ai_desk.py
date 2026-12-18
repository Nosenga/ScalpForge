"""Unit tests for strategies/ai_desk.py: every agent on its own, CHIEF, the error rule and the logger."""

import json
from dataclasses import replace
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from scalpforge.config import Settings
from strategies import ai_desk as ad

SET = Settings(trading_enabled=False, allowed_symbols=["XAUUSD"], max_lot=0.05, max_losing_trades_day=3,
               max_daily_loss_pct=40)
META = {"point": 0.01, "tick_size": 0.01, "tick_value": 1.0, "volume_step": 0.01, "volume_min": 0.01}


def candles(end_utc="2026-12-15 13:00", n=300, base=2000.0, last=None, drift=0.0):
    """Flat M5 gold with a 1.0 range per candle; Asia (19:00-03:00 NY = 00:00-08:00 UTC in Dec) high 2001, low 1999."""
    t = pd.date_range(end=end_utc, periods=n, freq="5min")
    c = base + drift * np.arange(n)
    df = pd.DataFrame({"time": t, "open": c, "high": c + 1.0, "low": c - 1.0, "close": c})
    if last is not None:
        df.loc[df.index[-1], ["close", "high"]] = [last, max(last, df["high"].iloc[-1])]
    return df


def test_asian_range_and_scan_buy_near_high():
    df = candles(last=2000.95)                          # 13:00 UTC = 08:00 NY, inside the window
    rng = ad.asian_range(df)
    assert rng["high"] == 2001.0 and rng["low"] == 1999.0 and rng["bars"] >= 48
    r = ad.scan_agent(df, ad.DeskConfig())
    assert r.verdict == ad.APPROVE and r.data["direction"] == "BUY"
    assert r.data["target_distance"] == round(3 * r.data["stop_distance"], 4)


def test_scan_sell_near_low_and_none_in_middle():
    assert ad.scan_agent(candles(last=1999.1), ad.DeskConfig()).data["direction"] == "SELL"
    far = ad.scan_agent(candles(last=2010.0), ad.DeskConfig())
    assert far.verdict == ad.ABSTAIN and far.data["direction"] is None


def test_scan_abstains_outside_new_york_window():
    r = ad.scan_agent(candles(end_utc="2026-12-15 18:00", last=2000.95), ad.DeskConfig())   # 13:00 NY
    assert r.verdict == ad.ABSTAIN and "outside" in r.reason


def test_keyword_sentiment():
    s = ad.keyword_sentiment(["Gold rallies as dollar falls after Fed rate cut", "Football results"])
    assert s["score"] == 1.0 and s["headlines"] == 1
    assert ad.keyword_sentiment(["Hawkish Powell: yields rise"])["score"] == -1.0
    assert ad.keyword_sentiment(["Apple launches a phone"]) is None


def test_fetch_headlines_keeps_last_6_hours_and_survives_bad_feeds():
    now = datetime(2026, 12, 15, 12, 0, tzinfo=timezone.utc)
    rss = (b"<rss><channel>"
           b"<item><title>Gold higher on safe haven</title><pubDate>Tue, 15 Dec 2026 10:00:00 GMT</pubDate></item>"
           b"<item><title>Old news</title><pubDate>Mon, 14 Dec 2026 10:00:00 GMT</pubDate></item>"
           b"</channel></rss>")

    def opener(url):
        if "bad" in url:
            raise OSError("blocked")
        return rss
    got = ad.fetch_headlines(("https://bad", "https://ok"), 6, now, opener)
    assert [h["title"] for h in got] == ["Gold higher on safe haven"]


def test_crawler_never_votes_and_reports_none_without_news():
    r = ad.crawler_agent(ad.DeskConfig(), headlines=[{"title": "Sports"}])
    assert r.verdict == ad.ABSTAIN and r.data["sentiment"] is None
    r = ad.crawler_agent(ad.DeskConfig(), headlines=[{"title": "Gold jumps on war fears"}])
    assert r.verdict == ad.ABSTAIN and r.data["sentiment"] == 1.0


def test_social_agrees_disagrees_neutral():
    up = candles(drift=0.1)
    assert ad.social_agent("BUY", 0.8, up).verdict == ad.APPROVE
    assert ad.social_agent("SELL", 0.8, up).verdict == ad.VETO
    assert ad.social_agent("BUY", None, up).verdict == ad.ABSTAIN
    assert ad.social_agent("SELL", -0.1, up).verdict == ad.ABSTAIN         # -0.075 + 0.25 = 0.175 < 0.2: neutral


def test_vet_uses_m15_ema_slope():
    up, down = ad.m15_from_m5(candles(drift=0.1)), ad.m15_from_m5(candles(drift=-0.1))
    assert ad.vet_agent("BUY", up).verdict == ad.APPROVE
    assert ad.vet_agent("BUY", down).verdict == ad.VETO
    assert ad.vet_agent("SELL", down).verdict == ad.APPROVE


def test_m15_drops_forming_candle():
    df = candles(end_utc="2026-12-15 13:05")             # 13:00 and 13:05 closed: 13:00 M15 candle not done
    assert ad.m15_from_m5(df)["time"].iloc[-1] == pd.Timestamp("2026-12-15 12:45")


def test_size_math_cap_and_veto():
    r = ad.size_agent(2.0, 10_000, META, max_lot=0.05)           # 1% of 10k = 100; 2.0 stop = 200/lot -> 0.5 -> cap
    assert r.verdict == ad.APPROVE and r.data["lot"] == 0.05
    r = ad.size_agent(2.0, 2_000, META, max_lot=0.05)            # 20 / 200 = 0.10 -> cap 0.05
    assert r.data["lot"] == 0.05
    r = ad.size_agent(2.0, 1_000, META, max_lot=0.5)             # 10 / 200 = 0.05
    assert r.data["lot"] == 0.05 and r.data["risk_percent"] == 1.0
    r = ad.size_agent(5.0, 90, META, max_lot=0.05)               # min lot 0.01 risks 5 = 5.6% of 90
    assert r.verdict == ad.VETO


def ctx(**kw):
    base = {"symbol": "XAUUSD", "account": {"trade_mode": "DEMO", "balance": 1000, "equity": 1000},
            "meta": META, "tick": {"bid": 2000.0, "ask": 2000.34}, "positions": [], "day_start_balance": 1000,
            "losses_today": 0}
    return {**base, **kw}


def test_risk_agent_rules():
    assert ad.risk_agent("BUY", 3.0, ctx(), SET, paper=True).verdict == ad.APPROVE
    assert ad.risk_agent("BUY", 3.0, ctx(), SET, paper=False).verdict == ad.VETO      # TRADING_ENABLED off
    real = ctx(account={"trade_mode": "REAL", "balance": 1000, "equity": 1000})
    assert "DEMO" in ad.risk_agent("BUY", 3.0, real, SET, paper=True).reason
    assert ad.risk_agent("BUY", 3.0, ctx(losses_today=3), SET, paper=True).verdict == ad.VETO
    assert "Spread" in ad.risk_agent("BUY", 1.0, ctx(), SET, paper=True).reason        # 34 pts > 25% of 100
    busy = ctx(paper_positions=[{"symbol": "XAUUSD", "comment": ad.TAG}])
    assert "already open" in ad.risk_agent("SELL", 3.0, busy, SET, paper=True).reason


def test_chief():
    A = lambda n, v: ad.AgentResult(n, v, "")  # noqa: E731
    assert ad.chief_agent([A("a", ad.APPROVE)] * 3).verdict == ad.APPROVE
    assert ad.chief_agent([A("a", ad.APPROVE)] * 2 + [A("b", ad.ABSTAIN)]).verdict == ad.ABSTAIN
    assert ad.chief_agent([A("a", ad.APPROVE)] * 5 + [A("v", ad.VETO)]).verdict == ad.VETO


def test_broken_agent_abstains():
    def boom():
        raise RuntimeError("feed down")
    r = ad.safe("crawler", boom)
    assert r.verdict == ad.ABSTAIN and "feed down" in r.reason


def test_pipeline_end_to_end_and_switched_off_agents(tmp_path):
    df = candles(last=2000.95, drift=0.0)
    df["close"] = df["close"] + np.linspace(0, 0.5, len(df))          # gentle uptrend for VET
    df.loc[df.index[-1], "close"] = 2000.95
    cfg = ad.DeskConfig(mode="paper")
    news = [{"title": "Gold rises as dollar weakens"}]
    d = ad.run_pipeline(df, ctx(tick={"bid": 2000.95, "ask": 2001.29}), cfg, SET, headlines=news)
    verdicts = {r.agent: r.verdict for r in d["results"]}
    assert verdicts["scan"] == ad.APPROVE and verdicts["crawler"] == ad.ABSTAIN
    assert d["chief"].verdict in (ad.APPROVE, ad.VETO, ad.ABSTAIN)
    if d["chief"].verdict == ad.APPROVE:
        assert d["order"]["action"] == "BUY" and d["order"]["sl_distance"] > 0
    off = ad.run_pipeline(df, ctx(), replace(cfg, agents=("scan", "size", "risk")), SET, headlines=news)
    assert {r.agent: r.reason for r in off["results"]}["vet"] == "switched off"
    path = tmp_path / "log.jsonl"
    ad.log_decision(d, str(path), "paper")
    row = json.loads(path.read_text().splitlines()[0])
    assert [a["agent"] for a in row["agents"]][:2] == ["scan", "crawler"] and "chief" in row


def test_pipeline_quiet_without_setup():
    d = ad.run_pipeline(candles(last=2010.0), ctx(), ad.DeskConfig(), SET, headlines=[])
    assert d["order"] is None and len(d["results"]) == 1 and d["chief"].verdict == ad.ABSTAIN


def test_fills_demo_uses_place_order_with_tag():
    calls = []
    place = lambda *a, **kw: calls.append((a, kw)) or {"success": True}  # noqa: E731
    order = {"symbol": "XAUUSD", "action": "SELL", "lot": 0.01, "sl_distance": 3.0, "tp_distance": 9.0}
    assert ad.fills_agent(order, "demo", SET, place=place)["success"]
    a, kw = calls[0]
    assert a[:5] == ("XAUUSD", "SELL", 0.01, 3.0, 9.0) and kw["comment"] == ad.TAG
    assert ad.fills_agent(order, "off", SET)["success"] is False


def test_llm_is_optional_and_failure_safe():
    cfg = ad.DeskConfig(llm="groq", llm_key="k")
    ok = ad.llm_sentiment(["Gold up"], cfg, poster=lambda u, b, h: {"choices": [{"message": {"content": "0.6"}}]})
    assert ok["score"] == 0.6
    def bad(u, b, h):
        raise OSError("no network")
    assert ad.llm_sentiment(["Gold up"], cfg, poster=bad) is None
    assert ad.llm_sentiment(["Gold up"], ad.DeskConfig()) is None              # off by default


def test_default_config_is_off(monkeypatch):
    for k in ("AI_DESK_MODE", "AI_DESK_AGENTS"):
        monkeypatch.delenv(k, raising=False)
    assert ad.DeskConfig.from_env().mode == "off"
    monkeypatch.setenv("AI_DESK_MODE", "live")                                 # unknown -> off
    assert ad.DeskConfig.from_env().mode == "off"


def test_size_limit_is_strict_in_demo_and_loose_in_paper():
    df = candles(last=2000.95)
    df["close"] = df["close"] + np.linspace(0, 0.5, len(df))
    df.loc[df.index[-1], "close"] = 2000.95
    small = ctx(account={"trade_mode": "DEMO", "balance": 20, "equity": 20}, tick={"bid": 2000.95, "ask": 2001.29})
    paper = ad.run_pipeline(df, small, ad.DeskConfig(mode="paper"), SET, headlines=[])
    demo = ad.run_pipeline(df, small, ad.DeskConfig(mode="demo"), SET, headlines=[])
    size = lambda d: next(r for r in d["results"] if r.agent == "size")  # noqa: E731
    assert size(paper).verdict == ad.APPROVE and size(demo).verdict == ad.VETO
