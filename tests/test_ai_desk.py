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


# ---------------------------------------------------------------- follow-ups: kill rule, tally, headlines, runner
def test_kill_rule_collecting_pass_kill():
    now = datetime(2027, 3, 20, tzinfo=timezone.utc)
    early = ad.kill_rule([{"r": 1.0}] * 5, "2027-03-01", now)
    assert early["status"] == "collecting" and early["trading_days"] == 15
    good = [{"r": x} for x in [0.6, -0.2, 0.5, 0.1, 0.4] * 20]                # +0.28R, high t
    assert ad.kill_rule(good, "2026-12-21", now)["status"] == "pass"
    flat = [{"r": x} for x in [1.0, -1.0] * 40]
    k = ad.kill_rule(flat, "2026-12-21", now)
    assert k["status"] == "kill" and "AI_DESK_MODE=off" in k["text"]
    assert ad.kill_rule([], None, now)["status"] == "collecting"


def test_daily_tally_counts_vetoes_and_errors():
    t = ad.DailyTally("full", ad.ALL_AGENTS)
    t.reset("2026-12-21")
    R = ad.AgentResult
    t.add({"results": [R("scan", ad.APPROVE, ""), R("vet", ad.VETO, "x"), R("crawler", ad.ABSTAIN, "agent error: boom")]}, False)
    t.add({"results": [R("scan", ad.ABSTAIN, "")]}, False)
    t.add({"results": [R("scan", ad.APPROVE, ""), R("vet", ad.APPROVE, "")]}, True)
    row = t.summary([0.5, -1.0])
    assert row["type"] == "daily_summary" and row["candles"] == 3 and row["setups"] == 2 and row["trades_taken"] == 1
    assert row["vetoes"] == {"VET": 1} and row["agent_errors"] == {"CRAWLER": 1} and row["avg_R"] == -0.25
    assert "CHIEF" in row["agents_on"]


def test_paper_results_reads_only_its_desk(tmp_path):
    p = tmp_path / "events.jsonl"
    rows = [{"kind": "paper_exit", "job": "ai_desk:XAUUSD:M5", "r": 3.0, "time": "2026-12-21T10:00:00"},
            {"kind": "paper_exit", "job": "ai_desk_core:XAUUSD:M5", "r": -1.0, "time": "2026-12-21T10:00:00"},
            {"kind": "paper", "job": "ai_desk:XAUUSD:M5", "time": "2026-12-21T09:00:00"}]
    p.write_text("\n".join(json.dumps(r) for r in rows))
    assert [x["r"] for x in ad.paper_results(str(p), "ai_desk:XAUUSD:M5")] == [3.0]


def test_headline_recorder_writes_once_after_30_minutes_and_survives_restart(tmp_path):
    path = str(tmp_path / "h.jsonl")
    t0 = datetime(2026, 12, 21, 9, 0, tzinfo=timezone.utc)
    rec = ad.HeadlineRecorder(path)
    assert rec.add([{"title": "Gold rallies on safe haven bid", "time": "x"}, {"title": "Gold rallies on safe haven bid"}], t0, 2000.0) == 1
    assert rec.resolve(t0 + pd.Timedelta(minutes=10), 2001.0) == 0
    rec2 = ad.HeadlineRecorder(path)                                           # restart: pending is kept
    assert len(rec2.pending) == 1 and rec2.add([{"title": "Gold rallies on safe haven bid"}], t0, 1.0) == 0
    assert rec2.resolve(t0 + pd.Timedelta(minutes=31), 2003.5, atr_value=1.75) == 1
    row = json.loads(open(path).read().splitlines()[0])
    assert row["move"] == 3.5 and row["move_atr"] == 2.0 and row["keyword_score"] == 1.0 and row["relevant"]
    assert ad.HeadlineRecorder(path).add([{"title": "Gold rallies on safe haven bid"}], t0, 1.0) == 0   # dedupe from file


class FakeBot:
    def __init__(self):
        self.settings, self.logs, self.paper = SET, [], {}

    def log(self, kind, msg, **kw):
        self.logs.append((kind, msg))

    def _paper_open(self, job, action, sl, tp, meta):
        self.paper[job["key"]] = {"action": action}


def test_runner_runs_full_and_core_desks_logs_and_rolls_day(tmp_path, monkeypatch):
    from scalpforge import mt5_link
    df = candles(last=2000.95)
    df["close"] = df["close"] + np.linspace(0, 0.5, len(df))
    df.loc[df.index[-1], "close"] = 2000.95
    forming = pd.concat([df, df.tail(1).assign(time=df["time"].iloc[-1] + pd.Timedelta(minutes=5))], ignore_index=True)
    monkeypatch.setattr(mt5_link, "rates", lambda *a, **k: forming)
    monkeypatch.setattr(mt5_link, "account", lambda: {"trade_mode": "DEMO", "balance": 1000, "equity": 1000})
    monkeypatch.setattr(mt5_link, "symbol_meta", lambda *a: META)
    monkeypatch.setattr(mt5_link, "tick", lambda *a: {"bid": 2000.95, "ask": 2001.29})
    monkeypatch.setattr(mt5_link, "positions", lambda *a: [])
    monkeypatch.setattr(mt5_link, "day_start_balance", lambda *a: 1000)
    monkeypatch.setattr(mt5_link, "losing_trades_today", lambda *a: 0)
    monkeypatch.setattr(ad, "fetch_headlines", lambda *a, **k: [{"title": "Gold jumps as dollar falls"}])
    bot = FakeBot()
    r = ad.AIDeskRunner(bot, ad.DeskConfig(mode="paper"), state_dir=str(tmp_path))
    out = r.tick()
    assert set(out) == {"XAUUSD full", "XAUUSD core"} and r.tick() is None                  # once per candle
    rows = [json.loads(x) for x in open(tmp_path / "ai_desk_log.jsonl").read().splitlines()]
    assert {x["desk"] for x in rows} == {"full", "core"} and all(x["type"] == "decision" for x in rows)
    core = next(x for x in rows if x["desk"] == "core")
    assert {a["agent"] for a in core["agents"]} >= {"vet"} and \
        next(a for a in core["agents"] if a["agent"] == "vet")["reason"] == "switched off"
    if out["XAUUSD core"]["order"]:
        assert "ai_desk_core:XAUUSD:M5" in bot.paper
    r.tally[("XAUUSD", "full")].date = "2026-12-20"                            # pretend yesterday
    r.tally[("XAUUSD", "core")].date = "2026-12-20"
    r._roll_day("2026-12-21")
    rows = [json.loads(x) for x in open(tmp_path / "ai_desk_log.jsonl").read().splitlines()]
    assert [x["desk"] for x in rows if x["type"] == "daily_summary"] == ["full", "core"]
    st = r.status()
    assert st["desks"]["XAUUSD full"]["kill_rule"]["status"] == "collecting" and "XAUUSD full" in st["last"]
    assert st["desks"]["XAUUSD full"]["kill_rule"]["started"] is not None
    assert st["desks"]["XAUUSD full"]["paper_account"]["start"] == 1650.0
    assert len(r.headlines["XAUUSD"].pending) == 1


def test_runner_off_does_nothing(tmp_path):
    r = ad.AIDeskRunner(FakeBot(), ad.DeskConfig(mode="off"), state_dir=str(tmp_path))
    assert r.tick() is None and r.headlines is None and r.status()["mode"] == "off"


def test_btc_keywords_differ_from_gold():
    war = ["Missile attack sparks war fears, stocks fall"]
    assert ad.keyword_sentiment(war, "XAUUSD")["score"] == 1.0        # safe haven for gold
    assert ad.keyword_sentiment(war, "BTCUSD")["score"] == -1.0       # risk-off for bitcoin
    assert ad.keyword_sentiment(["Bitcoin ETF inflows hit record high"], "BTCUSD")["score"] == 1.0
    assert ad.keyword_sentiment(["Crypto exchange hack drains funds"], "BTCUSD")["score"] == -1.0


def test_symbols_from_env(monkeypatch):
    monkeypatch.setenv("AI_DESK_SYMBOLS", "xauusd, BTCUSD")
    c = ad.DeskConfig.from_env()
    assert c.symbols == ("XAUUSD", "BTCUSD") and c.symbol == "XAUUSD"
    monkeypatch.delenv("AI_DESK_SYMBOLS")
    monkeypatch.setenv("AI_DESK_SYMBOL", "BTCUSD")
    assert ad.DeskConfig.from_env().symbols == ("BTCUSD",)


def test_runner_keeps_symbols_apart_and_one_failing_symbol_does_not_stop_the_other(tmp_path, monkeypatch):
    from scalpforge import mt5_link
    gold = candles(last=2000.95)
    btc = candles(base=44000.0, last=44000.95)
    def rates(sym, *a, **k):
        if sym == "EURUSD":
            raise RuntimeError("market closed")
        df = gold if sym == "XAUUSD" else btc
        return pd.concat([df, df.tail(1).assign(time=df["time"].iloc[-1] + pd.Timedelta(minutes=5))], ignore_index=True)
    monkeypatch.setattr(mt5_link, "rates", rates)
    monkeypatch.setattr(mt5_link, "account", lambda: {"trade_mode": "DEMO", "balance": 1000, "equity": 1000})
    monkeypatch.setattr(mt5_link, "symbol_meta", lambda *a: META)
    monkeypatch.setattr(mt5_link, "tick", lambda sym, s: {"bid": 2000.95, "ask": 2001.29} if sym == "XAUUSD"
                        else {"bid": 44000.95, "ask": 44001.29})
    for f in ("positions", "day_start_balance", "losing_trades_today"):
        monkeypatch.setattr(mt5_link, f, lambda *a, f=f: [] if f == "positions" else 0)
    calls = []
    monkeypatch.setattr(ad, "fetch_headlines", lambda *a, **k: calls.append(1) or [{"title": "Bitcoin jumps as dollar falls"}])
    bot = FakeBot()
    r = ad.AIDeskRunner(bot, ad.DeskConfig(mode="paper", symbols=("XAUUSD", "EURUSD", "BTCUSD")), state_dir=str(tmp_path))
    out = r.tick()
    assert set(out) == {"XAUUSD full", "XAUUSD core", "BTCUSD full", "BTCUSD core"}
    assert len(calls) == 1                                                   # headlines fetched once per pass
    assert any("EURUSD" in m for k, m in bot.logs if k == "error")
    rows = [json.loads(x) for x in open(tmp_path / "ai_desk_log.jsonl").read().splitlines()]
    assert {x["symbol"] for x in rows} == {"XAUUSD", "BTCUSD"}
    assert (tmp_path / "ai_desk_headlines_BTCUSD_pending.json").exists()
    st = r.status()
    assert st["desks"]["BTCUSD full"]["key"] == "ai_desk:BTCUSD:M5" and st["desks"]["BTCUSD core"]["key"] == "ai_desk_core:BTCUSD:M5"


def test_feed_is_filled_live_and_seeded_from_the_log_after_restart(tmp_path):
    r = ad.AIDeskRunner(FakeBot(), ad.DeskConfig(mode="paper"), state_dir=str(tmp_path))
    d = ad.run_pipeline(candles(last=2000.95), ctx(), ad.DeskConfig(mode="paper"), SET, headlines=[])
    ad.log_decision(d, r.log_path, "paper", {"success": True, "paper": True}, desk="core")
    r2 = ad.AIDeskRunner(FakeBot(), ad.DeskConfig(mode="paper"), state_dir=str(tmp_path))
    item = r2.status()["feed"][0]
    assert item["desk"] == "core" and item["symbol"] == "XAUUSD" and item["filled"] and item["direction"] == "BUY"
    assert item["votes"][0]["agent"] == "scan"


# ---------------------------------------------------------------- EMA20/50 pullback-bounce setup
def bounce(direction=1, n=120, vol=3.0):
    """Trend with a last candle that dips to EMA20 and closes above the previous high (mirror for -1)."""
    t = pd.date_range(end="2026-12-15 13:00", periods=n, freq="1min")
    c = 2000 + direction * 0.5 * np.arange(n)
    df = pd.DataFrame({"time": t, "open": c, "high": c + vol, "low": c - vol, "close": c})
    e20 = df["close"].ewm(span=20, adjust=False).mean().iloc[-2]
    i = df.index[-1]
    if direction == 1:
        df.loc[i, ["low", "close", "high"]] = [e20 - 1, df["high"].iloc[-2] + 0.5, df["high"].iloc[-2] + 1]
    else:
        df.loc[i, ["high", "close", "low"]] = [e20 + 1, df["low"].iloc[-2] - 0.5, df["low"].iloc[-2] - 1]
    return df


def test_ema_bounce_buy_sell_quiet_and_long_only():
    cfg = ad.DeskConfig(setup="ema_bounce")
    b = ad.ema_bounce_agent(bounce(1), cfg)
    assert b.verdict == ad.APPROVE and b.data["direction"] == "BUY"
    assert abs(b.data["stop_distance"] - b.data["close"] * 0.0015) < 1e-3 and abs(b.data["target_distance"] - 2 * b.data["stop_distance"]) < 1e-3
    assert ad.ema_bounce_agent(bounce(-1), cfg).data["direction"] == "SELL"
    assert ad.ema_bounce_agent(bounce(-1), replace(cfg, ema_side="long")).verdict == ad.ABSTAIN
    quiet = ad.ema_bounce_agent(bounce(1, vol=0.5), cfg)
    assert quiet.verdict == ad.ABSTAIN and "quiet" in quiet.reason


def test_setups_from_env(monkeypatch):
    monkeypatch.setenv("AI_DESK_SETUPS", "asia, ema_bounce, nonsense")
    monkeypatch.setenv("AI_DESK_EMA_TF", "m1")
    c = ad.DeskConfig.from_env()
    assert c.setups == ("asia", "ema_bounce") and c.ema_tf == "M1"
    monkeypatch.delenv("AI_DESK_SETUPS")
    assert ad.DeskConfig.from_env().setups == ("asia",)                       # default unchanged


def test_runner_with_both_setups_keeps_asia_keys_and_adds_ema_desks(tmp_path, monkeypatch):
    from scalpforge import mt5_link
    m5 = candles(last=2000.95)
    m1 = bounce(1)
    def rates(sym, tf, *a, **k):
        df = m5 if tf == "M5" else m1
        return pd.concat([df, df.tail(1).assign(time=df["time"].iloc[-1] + pd.Timedelta(minutes=5 if tf == "M5" else 1))],
                         ignore_index=True)
    monkeypatch.setattr(mt5_link, "rates", rates)
    monkeypatch.setattr(mt5_link, "account", lambda: {"trade_mode": "DEMO", "balance": 100000, "equity": 100000})
    monkeypatch.setattr(mt5_link, "symbol_meta", lambda *a: META)
    monkeypatch.setattr(mt5_link, "tick", lambda *a: {"bid": 2060.0, "ask": 2060.34})
    for f in ("positions", "day_start_balance", "losing_trades_today"):
        monkeypatch.setattr(mt5_link, f, lambda *a, f=f: [] if f == "positions" else 0)
    monkeypatch.setattr(ad, "fetch_headlines", lambda *a, **k: [])
    bot = FakeBot()
    r = ad.AIDeskRunner(bot, ad.DeskConfig(mode="paper", setups=("asia", "ema_bounce")), state_dir=str(tmp_path))
    assert r.key("XAUUSD", "full") == "ai_desk:XAUUSD:M5" and r.key("XAUUSD", "ema core") == "ai_desk_ema_core:XAUUSD:M1"
    out = r.tick()
    assert set(out) == {"XAUUSD full", "XAUUSD core", "XAUUSD ema full", "XAUUSD ema core"}
    assert out["XAUUSD ema core"]["results"][0].data["direction"] == "BUY"
    assert out["XAUUSD ema core"]["order"] is not None and "ai_desk_ema_core:XAUUSD:M1" in bot.paper
    rows = [json.loads(x) for x in open(tmp_path / "ai_desk_log.jsonl").read().splitlines()]
    assert {x["setup"] for x in rows} == {"asia", "ema_bounce"}
    st = r.status()["desks"]
    assert st["XAUUSD ema full"]["tf"] == "M1" and st["XAUUSD full"]["setup"] == "asia"
    assert ad.desk_tag("ema_bounce", "M1") == "SF AIDESKEMA M1" and ad.desk_tag("asia", "M5") == ad.TAG


# ---- virtual paper account
def test_paper_account_compounds_and_tracks_drawdown():
    from strategies.ai_desk import paper_account
    res = [{"time": "2026-12-21T09:00:00+00:00", "r": 3.0}, {"time": "2026-12-21T10:00:00+00:00", "r": -1.0},
           {"time": "2026-12-21T11:00:00+00:00", "r": -1.0}]
    a = paper_account(res, 1650, 1.0)
    # 1650 * 1.03 = 1699.5; * 0.99 = 1682.505; * 0.99 = 1665.67995
    assert a["balance"] == 1665.68
    assert a["pnl"] == 15.68 and a["return_pct"] == 0.95
    assert a["max_dd_pct"] == round((1699.5 - 1665.67995) / 1699.5 * 100, 2)
    assert [p["balance"] for p in a["curve"]] == [1650.0, 1699.5, 1682.51, 1665.68]
    assert a["currency"] == "R" and a["trades"] == 3


def test_paper_account_empty_and_downsampled():
    from strategies.ai_desk import paper_account
    a = paper_account([], 1000, 2.0)
    assert a["balance"] == 1000 and a["pnl"] == 0 and len(a["curve"]) == 1
    res = [{"time": f"t{i}", "r": 0.5} for i in range(500)]
    b = paper_account(res, 1000, 1.0, max_points=50)
    assert len(b["curve"]) == 50 and b["curve"][0]["balance"] == 1000 and b["curve"][-1]["balance"] == b["balance"]


def test_paper_account_config_from_env(monkeypatch):
    from strategies.ai_desk import DeskConfig
    monkeypatch.setenv("AI_DESK_PAPER_BALANCE", "2000")
    monkeypatch.setenv("AI_DESK_PAPER_RISK_PERCENT", "0.5")
    c = DeskConfig.from_env()
    assert c.paper_balance == 2000 and c.paper_risk_percent == 0.5 and c.paper_currency == "R"
    monkeypatch.delenv("AI_DESK_PAPER_RISK_PERCENT")
    monkeypatch.setenv("AI_DESK_RISK_PERCENT", "2")
    assert DeskConfig.from_env().paper_risk_percent == 2.0
