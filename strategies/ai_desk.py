"""
AI Desk: a multi-agent decision pipeline for ScalpForge (idea: Vembit's "AI Desk").

Eight small "agents", each a plain function with one job, vote on every closed M5 candle:

    SCAN     finds the setup: close within 0.3 x ATR(14) of the Asian-session high (BUY) or low (SELL)
    CRAWLER  reads free RSS headlines from the last 6 hours and scores gold sentiment -1..+1 (does not vote)
    SOCIAL   CRAWLER's score + a 12-candle momentum check: agrees = APPROVE, disagrees = VETO, neutral = ABSTAIN
    VET      M15 EMA(20) slope in the trade's direction = APPROVE, else VETO
    SIZE     lot = balance x risk% / stop value per lot, capped at MAX_LOT; VETO if even the minimum lot risks too much
    RISK     scalpforge.risk_guard rules (DEMO only, 3 losing trades/day, daily loss, spread <= 25% of stop,
             one position per symbol)
    CHIEF    zero vetoes and at least 3 approvals -> go; every agent's verdict is logged to state/ai_desk_log.jsonl
    FILLS    paper: a pretend trade through the bot's watch-only paper book; demo: mt5_link.place_order
             (which runs risk_guard again, so DEMO-only can't be bypassed)

An agent that raises an exception counts as ABSTAIN (a broken agent never blocks or forces a trade).
Agents can be switched off one by one (AI_DESK_AGENTS), so each one's contribution can be measured.

HONEST STATUS (2026-12-18): SCAN + VET + RISK was backtested on gold M5 with full costs and walk-forward
(reports/ai_desk.md, reports/scripts/ai_desk_backtest.py). Read it before switching this on. News sentiment
(CRAWLER/SOCIAL) can't be backtested: there is no free archive of timestamped headlines, so its value is only
measurable forward, from the log.

KILL RULE (written down 2026-12-18, shown on the dashboard): after 60 trading days of paper trading, a desk whose
average is below +0.10R per trade or whose t-statistic is below 1.5 is switched off for good. No tuning.

Files (all in state/):
    ai_desk_log.jsonl        one "decision" line per closed M5 candle per desk (every agent's vote + reason), and one
                             "daily_summary" line per desk per UTC day (trades taken, vetoes per agent, paper avg R)
    ai_desk_headlines.jsonl  every new headline once, with its keyword score, gold's price when first seen and 30
                             minutes later (your own news dataset, to test later whether the scores predict anything)

Settings (.env), everything off by default:
    AI_DESK_MODE=off            off | paper (log + pretend trades, no orders) | demo (real orders, DEMO account only)
    AI_DESK_SYMBOLS=XAUUSD      comma-separated; each symbol gets its own desks, stats, kill-rule counter and
                                headline file (e.g. XAUUSD,BTCUSD). Backtest: gold ~flat, BTC LOSES (reports/ai_desk.md)
    AI_DESK_BTC=new             new: if BTCUSD is in AI_DESK_SYMBOLS it runs on its own slower desk, paper only
                                (strategies/btc_desk.py) | old: the M5 desks above, which lost every year | off
    AI_DESK_AGENTS=scan,crawler,social,vet,size,risk     drop a name to switch that agent off (it then abstains)
    AI_DESK_RISK_PERCENT=1.0    SIZE: risk per trade, % of balance
    AI_DESK_MAX_RISK_PERCENT=3.0  SIZE (demo mode): VETO if the broker's minimum lot would risk more than this
    AI_DESK_PAPER_MAX_RISK_PERCENT=100  same, in paper mode. Gold's Asian-range stops are ~$22 (median), so
                                0.01 lot risks ~R400 = ~24% of a R1,650 account: at 3% SIZE would veto every
                                trade. Paper mode therefore measures the SIGNAL; the log still shows the real risk %.
    AI_DESK_SETUPS=asia         which SCAN setups run, each with its own desks + kill-rule counters:
                                asia (Asian-range, M5) and/or ema_bounce (EMA20/50 pullback-bounce; backtest: LOSES)
    AI_DESK_EMA_TF=M1           ema_bounce timeframe (M1 or M5); AI_DESK_EMA_VOL=0.15 (ATR/close %),
                                AI_DESK_EMA_SL=0.15 (stop % of price), AI_DESK_EMA_RR=2.0, AI_DESK_EMA_SIDE=both|long
    AI_DESK_STOP=mid            mid (middle of the Asian range) | atr (1.5 x ATR)
    AI_DESK_RR=3.0              target = RR x stop
    AI_DESK_FEEDS=...           comma-separated RSS URLs (default: investingLive, ex-ForexLive, and FXStreet)
    AI_DESK_COMPARE=true        also run a "core" desk (SCAN + SIZE + RISK only, paper) next to the full one, so the
                                news/VET agents can be judged by comparison
    AI_DESK_LLM=off             off | gemini | groq: optional free LLM scores headlines instead of keywords
    AI_DESK_LLM_KEY=            your free API key (never commit it)
    AI_DESK_LLM_MODEL=          optional model name if the default is retired (Groq: llama-3.1-8b-instant). If the
                                call fails, CRAWLER falls back to keywords and its reason says "(keywords)".
"""

from __future__ import annotations

import json
import os
import re
from collections import deque
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import pandas as pd

APPROVE, VETO, ABSTAIN = "APPROVE", "VETO", "ABSTAIN"
TAG = "SF AIDESK M5"                     # MT5 order comment (the bot's 3-hour M5 time exit applies to it)
JOB_KEY = "ai_desk:{sym}:M5"
CORE_AGENTS = ("scan", "size", "risk")   # the "core" comparison desk: no news, no VET
DESK_KEYS = {"full": "ai_desk:{sym}:M5", "core": "ai_desk_core:{sym}:M5",
             "ema full": "ai_desk_ema:{sym}:{tf}", "ema core": "ai_desk_ema_core:{sym}:{tf}"}
SETUP_DESKS = {"asia": ("full", "core"), "ema_bounce": ("ema full", "ema core")}
TF_MIN = {"M1": 1, "M5": 5}


def desk_tag(setup: str, tf: str) -> str:
    """MT5 order comment / risk-guard tag: one open trade per symbol per setup."""
    return TAG if setup == "asia" else f"SF AIDESKEMA {tf}"
KILL_DAYS, KILL_MIN_R, KILL_MIN_T = 60, 0.10, 1.5
ALL_AGENTS = ("scan", "crawler", "social", "vet", "size", "risk")
DEFAULT_FEEDS = ("https://rss.investinglive.com", "https://www.fxstreet.com/rss/news")
NY_WINDOW = (3 * 60, 11 * 60)            # trade 03:00-11:00 New York time (London + early New York)
ASIA = (19 * 60, 3 * 60)                 # Asian range 19:00-03:00 New York time
MIN_ASIA_BARS = 48


@dataclass
class AgentResult:
    """One agent's vote. verdict is APPROVE, VETO or ABSTAIN; data carries numbers for the next agents."""
    agent: str
    verdict: str
    reason: str
    data: Dict[str, Any] = field(default_factory=dict)


@dataclass
class DeskConfig:
    mode: str = "off"
    symbol: str = "XAUUSD"
    symbols: tuple = ("XAUUSD",)
    agents: tuple = ALL_AGENTS
    near_atr: float = 0.3
    stop: str = "mid"
    stop_atr: float = 1.5
    rr: float = 3.0
    risk_percent: float = 1.0
    max_risk_percent: float = 3.0
    paper_max_risk_percent: float = 100.0
    paper_balance: float = 1650.0
    paper_risk_percent: float = 1.0
    paper_currency: str = "R"
    feeds: tuple = DEFAULT_FEEDS
    news_hours: float = 6.0
    compare: bool = True
    setup: str = "asia"
    setups: tuple = ("asia",)
    tf: str = "M5"
    ema_tf: str = "M1"
    ema_vol: float = 0.15
    ema_sl: float = 0.15
    ema_rr: float = 2.0
    ema_side: str = "both"
    llm: str = "off"
    llm_key: str = field(default="", repr=False)
    llm_model: str = ""
    btc: str = "old"                         # .env default is "new", see from_env

    @classmethod
    def from_env(cls) -> "DeskConfig":
        g = os.getenv
        mode = g("AI_DESK_MODE", "off").strip().lower()
        agents = tuple(a.strip().lower() for a in g("AI_DESK_AGENTS", ",".join(ALL_AGENTS)).split(",") if a.strip())
        setups = tuple(x.strip().lower() for x in g("AI_DESK_SETUPS", "asia").split(",") if x.strip() in SETUP_DESKS
                       or x.strip().lower() in SETUP_DESKS) or ("asia",)
        ema_tf = g("AI_DESK_EMA_TF", "M1").strip().upper()
        syms = tuple(x.strip().upper() for x in (g("AI_DESK_SYMBOLS") or g("AI_DESK_SYMBOL") or "XAUUSD").split(",")
                     if x.strip()) or ("XAUUSD",)
        feeds = tuple(u.strip() for u in g("AI_DESK_FEEDS", ",".join(DEFAULT_FEEDS)).split(",") if u.strip())
        return cls(mode=mode if mode in ("off", "paper", "demo") else "off",
                   symbol=syms[0], symbols=syms, agents=agents,
                   stop=g("AI_DESK_STOP", "mid").strip().lower(), rr=float(g("AI_DESK_RR", "3.0")),
                   risk_percent=float(g("AI_DESK_RISK_PERCENT", "1.0")),
                   max_risk_percent=float(g("AI_DESK_MAX_RISK_PERCENT", "3.0")),
                   paper_max_risk_percent=float(g("AI_DESK_PAPER_MAX_RISK_PERCENT", "100")), feeds=feeds,
                   paper_balance=float(g("AI_DESK_PAPER_BALANCE", "1650")),
                   paper_risk_percent=float(g("AI_DESK_PAPER_RISK_PERCENT", g("AI_DESK_RISK_PERCENT", "1.0"))),
                   paper_currency=(g("AI_DESK_PAPER_CURRENCY", "R").strip() or "R")[:4],
                   setups=setups, ema_tf=ema_tf if ema_tf in TF_MIN else "M1",
                   ema_vol=float(g("AI_DESK_EMA_VOL", "0.15")), ema_sl=float(g("AI_DESK_EMA_SL", "0.15")),
                   ema_rr=float(g("AI_DESK_EMA_RR", "2.0")),
                   ema_side="long" if g("AI_DESK_EMA_SIDE", "both").strip().lower() == "long" else "both",
                   compare=g("AI_DESK_COMPARE", "true").strip().lower() in ("1", "true", "yes", "on"),
                   llm=g("AI_DESK_LLM", "off").strip().lower(), llm_key=g("AI_DESK_LLM_KEY", "").strip(),
                   llm_model=g("AI_DESK_LLM_MODEL", "").strip(),
                   btc=(lambda b: b if b in ("new", "old", "off") else "new")(g("AI_DESK_BTC", "new").strip().lower()))


# ------------------------------------------------------------------ indicators
def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    """Wilder-style ATR from high/low/close."""
    pc = df["close"].shift()
    tr = pd.concat([df["high"] - df["low"], (df["high"] - pc).abs(), (df["low"] - pc).abs()], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / n, adjust=False).mean()


def _ny_minutes(t: pd.Timestamp) -> int:
    from zoneinfo import ZoneInfo
    ny = pd.Timestamp(t).tz_localize("UTC").tz_convert(ZoneInfo("America/New_York"))
    return ny.hour * 60 + ny.minute


def asian_range(m5: pd.DataFrame) -> Optional[Dict[str, float]]:
    """High/low of the latest Asian session (19:00-03:00 New York) that has ended before the last candle.

    m5: CLOSED candles, oldest first, UTC 'time'. Returns None if that session has fewer than 48 candles."""
    from zoneinfo import ZoneInfo
    ny = m5["time"].dt.tz_localize("UTC").dt.tz_convert(ZoneInfo("America/New_York"))
    mins = ny.dt.hour * 60 + ny.dt.minute
    day = ny.dt.tz_localize(None).dt.normalize()
    sess = day.where(mins < ASIA[0], day + pd.Timedelta(days=1))
    last_mins, last_sess = int(mins.iloc[-1]), sess.iloc[-1]
    if last_mins >= ASIA[0] or last_mins < ASIA[1]:
        return None                                    # still inside the Asian session
    rows = m5[(sess == last_sess) & ((mins >= ASIA[0]) | (mins < ASIA[1]))]
    if len(rows) < MIN_ASIA_BARS:
        return None
    return {"high": float(rows["high"].max()), "low": float(rows["low"].min()), "bars": int(len(rows))}


# ------------------------------------------------------------------ agents
def scan_agent(m5: pd.DataFrame, cfg: DeskConfig) -> AgentResult:
    """SCAN: BUY if the last close is within near_atr x ATR(14) of the Asian high, SELL if near the low.

    Only between 03:00 and 11:00 New York time. Also proposes the stop (mid-range or 1.5 ATR) and target."""
    if len(m5) < 60:
        return AgentResult("scan", ABSTAIN, f"only {len(m5)} candles")
    m = _ny_minutes(m5["time"].iloc[-1])
    if not (NY_WINDOW[0] <= m < NY_WINDOW[1]):
        return AgentResult("scan", ABSTAIN, "outside 03:00-11:00 New York", {"direction": None})
    rng = asian_range(m5)
    if rng is None:
        return AgentResult("scan", ABSTAIN, "no complete Asian range", {"direction": None})
    a = float(atr(m5).iloc[-1])
    c = float(m5["close"].iloc[-1])
    H, L = rng["high"], rng["low"]
    dh, dl = abs(c - H), abs(c - L)
    near = cfg.near_atr * a
    direction = "BUY" if dh <= near and dh <= dl else "SELL" if dl <= near else None
    if direction is None:
        return AgentResult("scan", ABSTAIN, f"close {c:.2f} not within {near:.2f} of Asia {L:.2f}-{H:.2f}",
                           {"direction": None})
    side = 1 if direction == "BUY" else -1
    stop = (c - (H + L) / 2) * side if cfg.stop == "mid" else cfg.stop_atr * a
    if stop <= 0.5 * a:
        stop = max(stop, 0.5 * a)                      # never a stop tighter than half an ATR
    return AgentResult("scan", APPROVE,
                       f"{direction}: close {c:.2f} is {min(dh, dl):.2f} from Asia {'high' if side == 1 else 'low'} "
                       f"({H:.2f}/{L:.2f}), ATR {a:.2f}",
                       {"direction": direction, "close": c, "atr": a, "asia_high": H, "asia_low": L,
                        "stop_distance": round(stop, 4), "target_distance": round(cfg.rr * stop, 4)})


def ema_bounce_agent(m: pd.DataFrame, cfg: DeskConfig) -> AgentResult:
    """SCAN (setup ema_bounce): EMA20/50 pullback-bounce on the last CLOSED candle (rule set of 2026-12-19).

    BUY: EMA20 > EMA50, ATR(14)/close > ema_vol %, low <= EMA20, close > EMA20, close > previous high.
    SELL: the mirror. Stop = ema_sl % of price, target = ema_rr x stop. BACKTEST (reports/ai_desk.md): loses on gold
    M5 and BTC M1/M5 after costs; gold M1 is about break-even on very few trades. Paper only."""
    if len(m) < 60:
        return AgentResult("scan", ABSTAIN, f"only {len(m)} candles")
    c = m["close"]
    e20, e50 = c.ewm(span=20, adjust=False).mean(), c.ewm(span=50, adjust=False).mean()
    atrp = float(atr(m).iloc[-1] / c.iloc[-1] * 100)
    hi, lo, cl = float(m["high"].iloc[-1]), float(m["low"].iloc[-1]), float(c.iloc[-1])
    ph, pl, a, b = float(m["high"].iloc[-2]), float(m["low"].iloc[-2]), float(e20.iloc[-1]), float(e50.iloc[-1])
    if atrp <= cfg.ema_vol:
        return AgentResult("scan", ABSTAIN, f"too quiet: ATR {atrp:.3f}% <= {cfg.ema_vol}%", {"direction": None})
    up = a > b and lo <= a and cl > a and cl > ph
    dn = a < b and hi >= a and cl < a and cl < pl and cfg.ema_side != "long"
    if not (up or dn):
        return AgentResult("scan", ABSTAIN, f"no bounce (EMA20 {a:.2f} {'>' if a > b else '<'} EMA50 {b:.2f})",
                           {"direction": None})
    direction = "BUY" if up else "SELL"
    stop = cl * cfg.ema_sl / 100
    return AgentResult("scan", APPROVE, f"{direction}: bounce off EMA20 {a:.2f}, close {cl:.2f} beyond previous "
                                        f"{'high' if up else 'low'}, ATR {atrp:.3f}%",
                       {"direction": direction, "close": cl, "stop_distance": round(stop, 4),
                        "target_distance": round(cfg.ema_rr * stop, 4)})


SCANS = {"asia": lambda m, cfg: scan_agent(m, cfg), "ema_bounce": lambda m, cfg: ema_bounce_agent(m, cfg)}


BULL_WORDS = ("rate cut", "cuts rates", "dovish", "safe haven", "safe-haven", "weaker dollar", "dollar falls",
              "dollar slips", "dollar weakens", "usd falls", "usd weaker", "yields fall", "yields drop", "geopolitic",
              "war", "attack", "missile", "recession", "gold rises", "gold rallies", "gold higher", "gold jumps",
              "gold climbs", "record high", "soft data", "jobless claims rise", "unemployment rises", "easing")
BEAR_WORDS = ("rate hike", "hikes rates", "hawkish", "stronger dollar", "dollar rises", "dollar gains",
              "dollar firms", "usd higher", "usd stronger", "yields rise", "yields climb", "yields jump", "risk-on",
              "ceasefire", "gold falls", "gold drops", "gold lower", "gold slips", "gold slides", "hot inflation",
              "strong jobs", "beats expectations", "tightening")
RELEVANT = re.compile(r"gold|xau|bullion|fed\b|fomc|powell|dollar|usd|yield|treasur|inflation|cpi|pce|payroll|nfp|"
                      r"rate|geopolit|war\b|tariff", re.I)

# Bitcoin reacts differently: war/fear is risk-OFF (bad for BTC), ETF flows and regulation matter.
BTC_BULL = ("rate cut", "cuts rates", "dovish", "weaker dollar", "dollar falls", "dollar weakens", "risk-on",
            "etf inflow", "inflows", "etf approval", "approves", "adoption", "reserve", "bitcoin rises", "bitcoin rallies",
            "bitcoin jumps", "bitcoin climbs", "bitcoin higher", "btc rises", "btc rallies", "btc jumps", "crypto rally",
            "record high", "all-time high", "short squeeze", "easing", "stimulus")
BTC_BEAR = ("rate hike", "hikes rates", "hawkish", "stronger dollar", "dollar rises", "dollar gains", "risk-off",
            "etf outflow", "outflows", "hack", "exploit", "ban", "crackdown", "lawsuit", "sues", "liquidation",
            "bitcoin falls", "bitcoin drops", "bitcoin slides", "bitcoin tumbles", "bitcoin lower", "btc falls",
            "btc drops", "btc slides", "crypto selloff", "crypto sell-off", "sell-off", "war", "attack", "missile",
            "tightening", "hot inflation", "bankruptcy", "insolvency")
BTC_RELEVANT = re.compile(r"bitcoin|btc|crypto|ether|etf|stablecoin|coinbase|binance|sec\b|fed\b|fomc|powell|dollar|"
                          r"usd|yield|inflation|cpi|rate|risk|war\b|tariff|nasdaq|stocks", re.I)

# symbol -> (asset name for the LLM, relevance filter, bullish words, bearish words)
PROFILES = {"XAUUSD": ("gold", RELEVANT, BULL_WORDS, BEAR_WORDS),
            "BTCUSD": ("bitcoin", BTC_RELEVANT, BTC_BULL, BTC_BEAR)}


def profile(symbol: str):
    return PROFILES.get(str(symbol).upper(), PROFILES["XAUUSD"])


def fetch_headlines(feeds: tuple, hours: float, now: Optional[datetime] = None,
                    opener: Callable[[str], bytes] = None) -> List[Dict[str, Any]]:
    """Titles from RSS/Atom feeds published in the last `hours`. A feed that fails is skipped."""
    now = now or datetime.now(timezone.utc)
    opener = opener or (lambda u: urllib.request.urlopen(
        urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0 ScalpForge"}), timeout=8).read())
    out = []
    for url in feeds:
        try:
            root = ET.fromstring(opener(url))
        except Exception:  # noqa: BLE001  (offline, blocked, bad XML)
            continue
        for item in root.iter():
            if item.tag.split("}")[-1] not in ("item", "entry"):
                continue
            kids = {c.tag.split("}")[-1]: (c.text or "") for c in item}
            title = kids.get("title", "").strip()
            stamp = kids.get("pubDate") or kids.get("published") or kids.get("updated") or ""
            try:
                t = parsedate_to_datetime(stamp) if "," in stamp else datetime.fromisoformat(stamp.replace("Z", "+00:00"))
                t = t if t.tzinfo else t.replace(tzinfo=timezone.utc)
            except (TypeError, ValueError):
                continue
            if title and now - timedelta(hours=hours) <= t <= now + timedelta(minutes=5):
                out.append({"title": title, "time": t.isoformat(), "source": url})
    return out


def keyword_sentiment(titles: List[str], symbol: str = "XAUUSD") -> Optional[Dict[str, Any]]:
    """Sentiment for the symbol from keywords: (bull - bear) / (bull + bear). None when no relevant headline has a
    keyword. Gold and bitcoin have their own word lists (PROFILES); other symbols use gold's."""
    _, relevant, bull_words, bear_words = profile(symbol)
    bull = bear = used = 0
    for t in titles:
        if not relevant.search(t):
            continue
        low = t.lower()
        b, s = sum(w in low for w in bull_words), sum(w in low for w in bear_words)
        if b or s:
            used += 1
            bull, bear = bull + b, bear + s
    if bull + bear == 0:
        return None
    return {"score": round((bull - bear) / (bull + bear), 3), "bull": bull, "bear": bear, "headlines": used}


def llm_sentiment(titles: List[str], cfg: DeskConfig, poster: Callable = None) -> Optional[Dict[str, Any]]:
    """Optional: ask a free LLM (Gemini or Groq free tier) for one gold-sentiment number -1..+1. None on any failure."""
    if cfg.llm not in ("gemini", "groq") or not cfg.llm_key or not titles:
        return None
    prompt = (f"Rate the combined effect of these headlines on the {profile(cfg.symbol)[0]} price over the next few hours, "
              "as ONE number from -1 (very bearish) to 1 (very bullish), 0 if unrelated. Reply with the number only.\n- "
              + "\n- ".join(titles[:40]))
    if cfg.llm == "gemini":
        url = ("https://generativelanguage.googleapis.com/v1beta/models/" + (cfg.llm_model or "gemini-2.0-flash")
               + ":generateContent?key="
               + cfg.llm_key)
        body, headers = {"contents": [{"parts": [{"text": prompt}]}]}, {}
        pick = lambda j: j["candidates"][0]["content"]["parts"][0]["text"]  # noqa: E731
    else:
        url = "https://api.groq.com/openai/v1/chat/completions"
        body = {"model": cfg.llm_model or "openai/gpt-oss-20b", "messages": [{"role": "user", "content": prompt}], "temperature": 0}
        headers = {"Authorization": f"Bearer {cfg.llm_key}"}
        pick = lambda j: j["choices"][0]["message"]["content"]  # noqa: E731
    poster = poster or (lambda u, b, h: json.loads(urllib.request.urlopen(urllib.request.Request(
        u, data=json.dumps(b).encode(), headers={"Content-Type": "application/json", **h}), timeout=15).read()))
    try:
        m = re.search(r"-?\d+(\.\d+)?", pick(poster(url, body, headers)))
        return {"score": max(-1.0, min(1.0, float(m.group()))), "headlines": len(titles), "llm": cfg.llm} if m else None
    except Exception:  # noqa: BLE001
        return None


def crawler_agent(cfg: DeskConfig, headlines: Optional[List[Dict[str, Any]]] = None,
                  now: Optional[datetime] = None) -> AgentResult:
    """CRAWLER: news sentiment for gold from the last 6 hours of free RSS headlines. Informational: always ABSTAIN.

    data['sentiment'] is -1..+1, or None when there is no relevant news (SOCIAL then abstains)."""
    if headlines is None:
        headlines = fetch_headlines(cfg.feeds, cfg.news_hours, now)
    titles = [h["title"] for h in headlines]
    res = llm_sentiment(titles, cfg) or keyword_sentiment(titles, cfg.symbol)
    if res is None:
        return AgentResult("crawler", ABSTAIN, f"{len(titles)} headlines, none relevant to {profile(cfg.symbol)[0]}",
                           {"sentiment": None, "count": len(titles)})
    return AgentResult("crawler", ABSTAIN,
                       f"sentiment {res['score']:+.2f} from {res.get('headlines', 0)} headline(s)"
                       + (f" via {res['llm']}" if res.get("llm") else " (keywords)"),
                       {"sentiment": res["score"], "count": len(titles), **{k: v for k, v in res.items() if k != "score"}})


def social_agent(direction: Optional[str], sentiment: Optional[float], m5: pd.DataFrame,
                 neutral: float = 0.2, lookback: int = 12) -> AgentResult:
    """SOCIAL: 0.75 x news sentiment + 0.25 x momentum sign (close vs 12 candles ago).

    Same sign as SCAN's direction -> APPROVE, opposite -> VETO, |combined| < 0.2 or no news -> ABSTAIN."""
    if direction is None:
        return AgentResult("social", ABSTAIN, "no setup")
    if sentiment is None:
        return AgentResult("social", ABSTAIN, "no relevant news")
    mom = float(np.sign(m5["close"].iloc[-1] - m5["close"].iloc[-1 - lookback])) if len(m5) > lookback else 0.0
    combined = 0.75 * float(sentiment) + 0.25 * mom
    data = {"sentiment": sentiment, "momentum": mom, "combined": round(combined, 3)}
    if abs(combined) < neutral:
        return AgentResult("social", ABSTAIN, f"neutral ({combined:+.2f})", data)
    side = 1 if direction == "BUY" else -1
    if np.sign(combined) == side:
        return AgentResult("social", APPROVE, f"news+momentum {combined:+.2f} agree with {direction}", data)
    return AgentResult("social", VETO, f"news+momentum {combined:+.2f} disagree with {direction}", data)


def m15_from_m5(m5: pd.DataFrame, tf_minutes: int = 5) -> pd.DataFrame:
    """Closed M15 candles built from M5 (or M1) candles: a 15-minute candle counts only once its last part closed."""
    g = m5.set_index("time").resample("15min", label="left", closed="left")
    m15 = pd.DataFrame({"close": g["close"].last(), "n": g["close"].count()}).dropna()
    last = m15.index[-1] if len(m15) else None
    if last is not None and m5["time"].iloc[-1] < last + pd.Timedelta(minutes=15 - tf_minutes):
        m15 = m15.iloc[:-1]                            # the newest 15-minute candle is still forming
    return m15.reset_index()


def vet_agent(direction: Optional[str], m15: pd.DataFrame, n: int = 20) -> AgentResult:
    """VET: the M15 EMA(20) must slope the trade's way (last value vs the one before)."""
    if direction is None:
        return AgentResult("vet", ABSTAIN, "no setup")
    if len(m15) < n + 2:
        return AgentResult("vet", ABSTAIN, f"only {len(m15)} M15 candles")
    e = m15["close"].ewm(span=n, adjust=False).mean()
    slope = float(e.iloc[-1] - e.iloc[-2])
    ok = slope > 0 if direction == "BUY" else slope < 0
    return AgentResult("vet", APPROVE if ok else VETO,
                       f"M15 EMA20 slope {slope:+.3f} {'matches' if ok else 'is against'} {direction}",
                       {"slope": slope})


def size_agent(stop_distance: Optional[float], balance: float, meta: Dict[str, float], max_lot: float,
               risk_percent: float = 1.0, max_risk_percent: float = 3.0) -> AgentResult:
    """SIZE: lot = balance x risk% / (stop distance x value of 1.0 price move per lot), rounded down to the
    volume step and capped at MAX_LOT. If the broker's minimum lot would risk more than max_risk_percent: VETO."""
    if not stop_distance or stop_distance <= 0:
        return AgentResult("size", ABSTAIN, "no stop distance")
    per_lot = stop_distance / meta["tick_size"] * meta["tick_value"]       # account currency lost at the stop, 1 lot
    if per_lot <= 0 or balance <= 0:
        return AgentResult("size", ABSTAIN, "no balance or tick value")
    step, vmin = meta.get("volume_step", 0.01), meta.get("volume_min", 0.01)
    raw = balance * risk_percent / 100 / per_lot
    lot = min(np.floor(raw / step + 1e-9) * step, max_lot)
    lot = round(max(lot, vmin), 2)
    risk_pct = lot * per_lot / balance * 100
    data = {"lot": lot, "raw_lot": round(raw, 4), "risk_percent": round(risk_pct, 2), "risk_money": round(lot * per_lot, 2)}
    if risk_pct > max_risk_percent:
        return AgentResult("size", VETO, f"minimum lot {lot} would risk {risk_pct:.1f}% (> {max_risk_percent}%)", data)
    return AgentResult("size", APPROVE, f"{lot} lot risks {risk_pct:.2f}% ({lot * per_lot:.2f})", data)


def risk_agent(direction: Optional[str], stop_distance: Optional[float], ctx: Dict[str, Any], settings,
               paper: bool = False, check=None) -> AgentResult:
    """RISK: scalpforge.risk_guard.check_order with live numbers (DEMO only, losing-trade limit, daily loss,
    spread <= 25% of stop, one position per symbol). In paper mode the master switches (TRADING_ENABLED, kill
    switch) are not checked, so the log shows what RISK would say about the trade itself."""
    if direction is None or not stop_distance:
        return AgentResult("risk", ABSTAIN, "no setup")
    if check is None:
        from scalpforge.risk_guard import check_order as check
    q = ctx["tick"]
    price = q["ask"] if direction == "BUY" else q["bid"]
    sl = price - stop_distance if direction == "BUY" else price + stop_distance
    s = replace(settings, trading_enabled=True) if paper else settings
    open_pos = list(ctx.get("positions", [])) + list(ctx.get("paper_positions", []))
    d = check(symbol=ctx["symbol"], action=direction, lot=ctx.get("lot", 0.01), price=price, stop_loss=sl,
              spread_points=(q["ask"] - q["bid"]) / ctx["meta"]["point"], point=ctx["meta"]["point"],
              account=ctx["account"], open_positions=open_pos, day_start_balance=ctx.get("day_start_balance", 0),
              settings=s, kill_on=False if paper else None, tag=ctx.get("tag", TAG),
              losses_today=ctx.get("losses_today", 0))
    return AgentResult("risk", APPROVE if d.allowed else VETO, d.reason, {"price": price, "sl": round(sl, 2)})


def chief_agent(results: List[AgentResult], min_approvals: int = 3) -> AgentResult:
    """CHIEF: go only with zero vetoes and at least `min_approvals` approvals."""
    vetoes = [r for r in results if r.verdict == VETO]
    approvals = [r for r in results if r.verdict == APPROVE]
    if vetoes:
        return AgentResult("chief", VETO, "vetoed by " + ", ".join(f"{r.agent} ({r.reason})" for r in vetoes))
    if len(approvals) < min_approvals:
        return AgentResult("chief", ABSTAIN, f"only {len(approvals)} approval(s), need {min_approvals}")
    return AgentResult("chief", APPROVE, "approved by " + ", ".join(r.agent for r in approvals))


def safe(agent: str, fn: Callable[..., AgentResult], *a, **kw) -> AgentResult:
    """Run an agent; any exception becomes ABSTAIN with the error as the reason."""
    try:
        return fn(*a, **kw)
    except Exception as e:  # noqa: BLE001
        return AgentResult(agent, ABSTAIN, f"agent error: {type(e).__name__}: {e}")


# ------------------------------------------------------------------ pipeline
def run_pipeline(m5: pd.DataFrame, ctx: Dict[str, Any], cfg: DeskConfig, settings,
                 headlines: Optional[List[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """One decision on the last CLOSED M5 candle. ctx: account, meta, tick, positions, day_start_balance,
    losses_today (and paper_positions). Returns {"candle", "results", "chief", "order"}; places nothing."""
    on = set(cfg.agents)
    off = lambda name: AgentResult(name, ABSTAIN, "switched off")  # noqa: E731
    scan = safe("scan", SCANS.get(cfg.setup, SCANS["asia"]), m5, cfg) if "scan" in on else off("scan")
    direction = scan.data.get("direction") if scan.verdict == APPROVE else None
    stop = scan.data.get("stop_distance")
    results = [scan]
    if direction is not None:            # nothing to vote on without a setup: skip the network call
        crawler = safe("crawler", crawler_agent, cfg, headlines) if "crawler" in on else off("crawler")
        results.append(crawler)
        results.append(safe("social", social_agent, direction, crawler.data.get("sentiment"), m5)
                       if "social" in on else off("social"))
        results.append(safe("vet", lambda: vet_agent(direction, m15_from_m5(m5, TF_MIN.get(cfg.tf, 5)))) if "vet" in on else off("vet"))
        size = (safe("size", size_agent, stop, float(ctx["account"].get("balance", 0)), ctx["meta"],
                     settings.max_lot, cfg.risk_percent,
                     cfg.max_risk_percent if cfg.mode == "demo" else cfg.paper_max_risk_percent)
                if "size" in on else off("size"))
        results.append(size)
        ctx = {**ctx, "lot": size.data.get("lot", settings.lot)}
        results.append(safe("risk", risk_agent, direction, stop, ctx, settings, cfg.mode != "demo")
                       if "risk" in on else off("risk"))
    chief = chief_agent(results) if direction else AgentResult("chief", ABSTAIN, "no setup")
    order = None
    if chief.verdict == APPROVE:
        lot = next((r.data.get("lot") for r in results if r.agent == "size" and r.data.get("lot")), settings.lot)
        order = {"symbol": cfg.symbol, "action": direction, "lot": lot, "sl_distance": stop,
                 "tp_distance": scan.data["target_distance"]}
    return {"symbol": cfg.symbol, "setup": cfg.setup, "candle": str(m5["time"].iloc[-1]), "results": results, "chief": chief, "order": order}


def log_decision(decision: Dict[str, Any], path: str, mode: str, fill: Optional[Dict[str, Any]] = None,
                 desk: str = "full") -> None:
    """Append one JSON line: every agent's verdict + reason, CHIEF's call, and what FILLS did."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    row = {"type": "decision", "symbol": decision.get("symbol"), "setup": decision.get("setup", "asia"), "desk": desk, "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), "mode": mode,
           "candle": decision["candle"], "agents": [asdict(r) for r in decision["results"]],
           "chief": asdict(decision["chief"]), "order": decision["order"], "fill": fill}
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=str) + "\n")


def _append(path: str, row: Dict[str, Any]) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=str) + "\n")


# ------------------------------------------------------------------ daily summary
class DailyTally:
    """Counts one desk's day; summary() gives the "daily_summary" log line."""

    def __init__(self, desk: str, agents: tuple):
        self.desk, self.agents = desk, tuple(agents)
        self.date: Optional[str] = None
        self.reset(None)

    def reset(self, date: Optional[str]) -> None:
        self.date, self.candles, self.setups, self.taken = date, 0, 0, 0
        self.vetoes: Dict[str, int] = {}
        self.errors: Dict[str, int] = {}

    def add(self, decision: Dict[str, Any], taken: bool) -> None:
        self.candles += 1
        self.setups += decision["results"][0].verdict == APPROVE
        self.taken += bool(taken)
        for r in decision["results"]:
            if r.verdict == VETO:
                self.vetoes[r.agent.upper()] = self.vetoes.get(r.agent.upper(), 0) + 1
            if r.reason.startswith("agent error"):
                self.errors[r.agent.upper()] = self.errors.get(r.agent.upper(), 0) + 1

    def summary(self, closed_r: List[float], symbol: str = "XAUUSD") -> Dict[str, Any]:
        return {"type": "daily_summary", "date": self.date, "symbol": symbol, "desk": self.desk, "candles": self.candles,
                "setups": self.setups, "trades_taken": self.taken, "vetoes": self.vetoes, "agent_errors": self.errors,
                "paper_closed": len(closed_r), "avg_R": round(float(np.mean(closed_r)), 3) if closed_r else None,
                "agents_on": [a.upper() for a in self.agents] + ["FILLS", "CHIEF"]}


def paper_results(events_path: str, key: str) -> List[Dict[str, Any]]:
    """Closed paper trades of one desk from the bot's activity log: [{"time", "r"}]."""
    out = []
    if not os.path.exists(events_path):
        return out
    with open(events_path, encoding="utf-8") as f:
        for line in f:
            if key not in line or '"paper_exit"' not in line:
                continue
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if e.get("kind") == "paper_exit" and e.get("job") == key and e.get("r") is not None:
                out.append({"time": e["time"], "r": float(e["r"])})
    return out


def paper_account(results: List[Dict[str, Any]], balance: float = 1650.0, risk_percent: float = 1.0,
                  currency: str = "R", max_points: int = 120) -> Dict[str, Any]:
    """A virtual account for one desk: starts at `balance`, each closed paper trade risks `risk_percent` of the
    balance at that moment (compounding), so a trade of r R changes it by balance * risk% * r. Paper only."""
    bal, peak, max_dd = float(balance), float(balance), 0.0
    curve = [{"time": results[0]["time"] if results else None, "balance": round(bal, 2)}]
    for x in results:
        bal += bal * risk_percent / 100.0 * float(x["r"])
        bal = max(bal, 0.0)
        peak = max(peak, bal)
        max_dd = max(max_dd, (peak - bal) / peak * 100 if peak > 0 else 0.0)
        curve.append({"time": x["time"], "balance": round(bal, 2)})
    if len(curve) > max_points:                      # keep the shape, send at most max_points to the browser
        step = (len(curve) - 1) / (max_points - 1)
        curve = [curve[round(i * step)] for i in range(max_points)]
    return {"start": round(float(balance), 2), "balance": round(bal, 2), "pnl": round(bal - balance, 2),
            "return_pct": round((bal / balance - 1) * 100, 2) if balance else 0.0, "max_dd_pct": round(max_dd, 2),
            "risk_percent": risk_percent, "currency": currency, "trades": len(results), "curve": curve}


# ------------------------------------------------------------------ kill rule
def kill_rule(results: List[Dict[str, Any]], started: Optional[str], today: Optional[datetime] = None,
              days: int = KILL_DAYS, min_r: float = KILL_MIN_R, min_t: float = KILL_MIN_T) -> Dict[str, Any]:
    """The written-down stop rule: after `days` trading days (Mon-Fri) of paper trading, avg R < min_r or
    t < min_t means switch it off for good. Before that: "collecting"."""
    today = today or datetime.now(timezone.utc)
    done = int(np.busday_count(str(started)[:10], (today + timedelta(days=1)).date().isoformat())) if started else 0
    rs = np.array([x["r"] for x in results], float)
    n = len(rs)
    avg = float(rs.mean()) if n else None
    t = float(rs.mean() / (rs.std(ddof=1) / np.sqrt(n))) if n > 2 and rs.std(ddof=1) > 0 else None
    out = {"trading_days": done, "days_needed": days, "trades": n, "avg_r": None if avg is None else round(avg, 3),
           "t": None if t is None else round(t, 2), "started": started,
           "rule": f"After {days} trading days: below {min_r:+.2f}R per trade or t below {min_t} = switch off for good, no tuning"}
    if done < days:
        out.update(status="collecting", text=f"Day {done} of {days}: keep running, don't judge yet")
    elif avg is not None and avg >= min_r and t is not None and t >= min_t:
        out.update(status="pass", text=f"Passed: {avg:+.3f}R, t {t:.2f} over {n} trades (still paper; next step is a decision, not tuning)")
    else:
        out.update(status="kill", text=f"KILL: {'no trades' if avg is None else f'{avg:+.3f}R, t {t if t is not None else 0:.2f}'} "
                                       f"after {done} trading days. Switch AI_DESK_MODE=off.")
    return out


# ------------------------------------------------------------------ headline dataset
class HeadlineRecorder:
    """Builds your own news dataset: each new headline is written once to ai_desk_headlines.jsonl with its keyword
    score, gold's price when first seen and 30 minutes later. Pending ones survive a restart (a small json file)."""

    def __init__(self, path: str, minutes: int = 30, symbol: str = "XAUUSD"):
        self.path, self.minutes, self.symbol = path, minutes, symbol
        self.pending_path = path.replace(".jsonl", "_pending.json")
        self.pending: List[Dict[str, Any]] = []
        self.seen: set = set()
        try:
            with open(self.pending_path, encoding="utf-8") as f:
                self.pending = json.load(f)
        except (OSError, ValueError):
            pass
        if os.path.exists(path):
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        self.seen.add(json.loads(line)["title"])
                    except (ValueError, KeyError):
                        continue
        self.seen.update(p["title"] for p in self.pending)

    def add(self, headlines: List[Dict[str, Any]], now: datetime, price: float) -> int:
        new = 0
        for h in headlines:
            if h["title"] in self.seen:
                continue
            self.seen.add(h["title"])
            ks = keyword_sentiment([h["title"]], self.symbol)
            self.pending.append({"symbol": self.symbol, "title": h["title"], "published": h.get("time"),
                                 "source": h.get("source"), "relevant": bool(profile(self.symbol)[1].search(h["title"])),
                                 "keyword_score": ks["score"] if ks else None,
                                 "seen": now.isoformat(timespec="seconds"), "price": price})
            new += 1
        return new

    def resolve(self, now: datetime, price: float, atr_value: Optional[float] = None) -> int:
        """Write every pending headline whose 30 minutes are up, with the price now and the move."""
        due = [p for p in self.pending if datetime.fromisoformat(p["seen"]) + timedelta(minutes=self.minutes) <= now]
        for p in due:
            move = price - p["price"]
            _append(self.path, {**p, "price_30m": price, "checked": now.isoformat(timespec="seconds"),
                                "move": round(move, 3), "move_atr": round(move / atr_value, 3) if atr_value else None})
        self.pending = [p for p in self.pending if p not in due]
        os.makedirs(os.path.dirname(self.pending_path) or ".", exist_ok=True)
        with open(self.pending_path, "w", encoding="utf-8") as f:
            json.dump(self.pending, f)
        return len(due)


def fills_agent(order: Dict[str, Any], mode: str, settings, bot=None, place=None, key: Optional[str] = None,
                tf: str = "M5", tag: str = TAG) -> Dict[str, Any]:
    """FILLS: paper -> a pretend trade in the bot's paper book (no order); demo -> mt5_link.place_order with the
    stop and target as price distances from the live fill (risk_guard runs again inside, DEMO only)."""
    if mode == "paper":
        if bot is None:
            return {"success": False, "reason": "paper mode needs the bot"}
        job = {"key": key or JOB_KEY.format(sym=order["symbol"]), "strategy": "ai_desk", "symbol": order["symbol"], "tf": tf}
        from scalpforge import mt5_link
        bot._paper_open(job, order["action"], order["sl_distance"], order["tp_distance"],
                        mt5_link.symbol_meta(order["symbol"], settings))
        return {"success": True, "paper": True}
    if mode == "demo":
        if place is None:
            from scalpforge.mt5_link import place_order as place
        return place(order["symbol"], order["action"], order["lot"], order["sl_distance"], order["tp_distance"],
                     settings, comment=tag, controls=getattr(bot, "controls", None))
    return {"success": False, "reason": f"mode {mode}: no order"}


class AIDeskRunner:
    """Called from the bot loop every poll; runs the desks once per newly closed M5 candle of each symbol.

    For every symbol in AI_DESK_SYMBOLS: a "full" desk (AI_DESK_AGENTS) and, with AI_DESK_COMPARE=true, a "core"
    desk (SCAN + SIZE + RISK, always paper). Each (symbol, desk) has its own paper trade, stats and kill-rule
    counter. Only full desks can send real orders, and only in demo mode."""

    def __init__(self, bot, cfg: Optional[DeskConfig] = None, state_dir: Optional[str] = None):
        from scalpforge.config import STATE_DIR
        self.bot = bot
        self.cfg = cfg or DeskConfig.from_env()
        self.state_dir = state_dir or STATE_DIR
        self.log_path = os.path.join(self.state_dir, "ai_desk_log.jsonl")
        self.events_path = os.path.join(self.state_dir, "events.jsonl")
        self.symbols = tuple(self.cfg.symbols) or (self.cfg.symbol,)
        self.btc = None                               # Bitcoin's own desk (strategies/btc_desk.py), paper only
        has_btc = "BTCUSD" in self.symbols
        if has_btc and self.cfg.btc != "old":         # its old M5 desks stop; their record stays in the logs
            self.symbols = tuple(x for x in self.symbols if x != "BTCUSD")
        self.desks: Dict[str, Dict[str, Any]] = {}     # desk name -> setup, agents, timeframe
        for setup in self.cfg.setups:
            full, core = SETUP_DESKS[setup]
            tf = "M5" if setup == "asia" else self.cfg.ema_tf
            self.desks[full] = {"setup": setup, "agents": tuple(self.cfg.agents), "tf": tf}
            if self.cfg.compare:
                self.desks[core] = {"setup": setup, "agents": CORE_AGENTS, "tf": tf}
        self.tally = {(sym, d): DailyTally(d, x["agents"]) for sym in self.symbols for d, x in self.desks.items()}
        self.headlines = ({sym: HeadlineRecorder(self.headline_path(sym), symbol=sym) for sym in self.symbols}
                          if self.enabled else None)
        self.last_candle: Dict[str, Any] = {}
        self.last: Dict[str, Dict[str, Any]] = {}
        self._status_cache = (None, None)
        self.feed: deque = deque(maxlen=40)          # newest decisions for the dashboard's live feed
        self._seed_feed()
        if has_btc and self.cfg.btc == "new" and self.enabled:
            from strategies.btc_desk import BtcDesk
            self.btc = BtcDesk(self)

    @staticmethod
    def feed_item(row: Dict[str, Any]) -> Dict[str, Any]:
        """A log row (or a fresh decision turned into one) -> a compact item for the dashboard feed."""
        votes = [{"agent": a["agent"], "verdict": a["verdict"], "reason": a["reason"]} for a in row.get("agents", [])]
        scan = next((a for a in row.get("agents", []) if a["agent"] == "scan"), {})
        fill = row.get("fill") or {}
        return {"time": row.get("time"), "candle": row.get("candle"), "symbol": row.get("symbol") or "XAUUSD",
                "desk": row.get("desk", "full"), "setup": row.get("setup", "asia"), "mode": row.get("mode"), "votes": votes,
                "direction": (scan.get("data") or {}).get("direction"),
                "chief": row.get("chief", {}).get("verdict"), "reason": row.get("chief", {}).get("reason"),
                "filled": bool(fill.get("success")), "paper": bool(fill.get("paper"))}

    def _seed_feed(self) -> None:
        """After a restart, fill the feed from the end of the log."""
        try:
            with open(self.log_path, "rb") as f:
                start = max(0, os.path.getsize(self.log_path) - 200_000)
                f.seek(start)
                lines = f.read().decode("utf-8", "replace").splitlines()[1 if start else 0:]   # first may be cut
        except OSError:
            return
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if row.get("type", "decision") == "decision":
                self.feed.appendleft(self.feed_item(row))

    @property
    def enabled(self) -> bool:
        return self.cfg.mode in ("paper", "demo")

    def headline_path(self, sym: str) -> str:
        name = "ai_desk_headlines.jsonl" if sym == "XAUUSD" else f"ai_desk_headlines_{sym}.jsonl"
        return os.path.join(self.state_dir, name)

    def key(self, sym: str, desk: str) -> str:
        return DESK_KEYS[desk].format(sym=sym, tf=self.desks.get(desk, {}).get("tf", "M5"))

    def started(self, sym: str, desk: Optional[str] = None) -> Optional[str]:
        """Date of the first logged decision for this symbol (and desk) = when its paper test began."""
        try:
            with open(self.log_path, encoding="utf-8") as f:
                for line in f:
                    row = json.loads(line)
                    if (row.get("type", "decision") == "decision" and (row.get("symbol") or "XAUUSD") == sym
                            and (desk is None or row.get("desk", "full") == desk)):
                        return row["time"][:10]
        except (OSError, ValueError, KeyError):
            pass
        return None

    def _roll_day(self, today: str) -> None:
        for (sym, desk), t in self.tally.items():
            if t.date and t.date != today:
                closed = [x["r"] for x in paper_results(self.events_path, self.key(sym, desk)) if x["time"][:10] == t.date]
                _append(self.log_path, t.summary(closed, sym))
            if t.date != today:
                t.reset(today)

    def tick(self) -> Optional[Dict[str, Any]]:
        if not self.enabled:
            return None
        now = datetime.now(timezone.utc)
        self._roll_day(now.date().isoformat())
        news: Optional[List[Dict[str, Any]]] = None
        done = {}
        for sym in self.symbols:
            try:
                done.update(self._tick_symbol(sym, now, news))
                news = self._news
            except Exception as e:  # noqa: BLE001  (one symbol failing, e.g. market closed, must not stop the other)
                msg = f"AI Desk {sym}: {e}"
                if self.bot.__dict__.get("last_eval", {}).get(f"ai_desk:{sym}", {}).get("result") != msg:
                    self.bot.log("error", msg)
                self.bot.__dict__.setdefault("last_eval", {})[f"ai_desk:{sym}"] = {"candle": "-", "result": msg}
        if self.btc:
            try:
                for desk in self.btc.step(now):
                    done[f"BTCUSD {desk}"] = self.btc.last[f"BTCUSD {desk}"]
                self.btc.error = ""
            except Exception as e:  # noqa: BLE001  (no internet or no MT5 price: retried in a minute)
                if self.btc.error != str(e):
                    self.bot.log("warn", f"AI Desk BTCUSD: {e}")
                self.btc.error = str(e)
        return done or None

    def _tick_symbol(self, sym: str, now: datetime, news: Optional[List[Dict[str, Any]]]) -> Dict[str, Any]:
        from scalpforge import mt5_link
        s = self.bot.settings
        self._news = news
        out: Dict[str, Any] = {}
        base = None
        for tf in sorted({x["tf"] for x in self.desks.values()}, key=lambda t: -TF_MIN[t]):   # M5 first
            m = mt5_link.rates(sym, tf, 400, s).iloc[:-1].reset_index(drop=True)   # drop the forming candle
            if len(m) == 0 or m["time"].iloc[-1] == self.last_candle.get((sym, tf)):
                continue
            self.last_candle[(sym, tf)] = m["time"].iloc[-1]
            if tf == "M5" or "M5" not in {x["tf"] for x in self.desks.values()}:
                price = float(m["close"].iloc[-1])
                try:                                    # one fetch per pass, shared by all symbols, desks and datasets
                    if news is None:
                        news = self._news = fetch_headlines(self.cfg.feeds, self.cfg.news_hours, now)
                    rec = self.headlines[sym]
                    rec.resolve(now, price, float(atr(m).iloc[-1]))
                    rec.add(news, now, price)
                except Exception as e:  # noqa: BLE001  (news problems never stop the desk; CRAWLER then abstains)
                    self.bot.log("warn", f"AI Desk headlines: {e}")
            if base is None:
                acc = mt5_link.account()
                base = {"symbol": sym, "account": acc, "meta": mt5_link.symbol_meta(sym, s),
                        "tick": mt5_link.tick(sym, s), "positions": mt5_link.positions(s),
                        "day_start_balance": mt5_link.day_start_balance(acc, s),
                        "losses_today": mt5_link.losing_trades_today(s)}
            paper = self.bot.__dict__.get("paper") or {}
            for desk, x in self.desks.items():
                if x["tf"] != tf:
                    continue
                key, tag = self.key(sym, desk), desk_tag(x["setup"], tf)
                mode = self.cfg.mode if desk in ("full", "ema full") else "paper"
                ctx = {**base, "tag": tag, "paper_positions": [{"symbol": sym, "comment": tag}] if key in paper else []}
                if mode == "paper":
                    ctx["positions"] = []               # paper desks only compete with their own paper trade
                cfg = replace(self.cfg, symbol=sym, agents=x["agents"], mode=mode, setup=x["setup"], tf=tf)
                decision = run_pipeline(m, ctx, cfg, s, headlines=news if news is not None else [])
                fill = (fills_agent(decision["order"], mode, s, self.bot, key=key, tf=tf, tag=tag)
                        if decision["order"] else None)
                log_decision(decision, self.log_path, mode, fill, desk=desk)
                self.feed.appendleft(self.feed_item({
                    "time": now.isoformat(timespec="seconds"), "candle": decision["candle"], "symbol": sym,
                    "desk": desk, "setup": x["setup"], "mode": mode, "agents": [asdict(r) for r in decision["results"]],
                    "chief": asdict(decision["chief"]), "fill": fill}))
                self.tally[(sym, desk)].add(decision, bool(fill and fill.get("success")))
                self.last[f"{sym} {desk}"] = decision
                out[f"{sym} {desk}"] = decision
                if decision["order"]:
                    self.bot.log("ai_desk", f"AI Desk ({sym} {desk}) {decision['chief'].reason}: "
                                            f"{decision['order']['action']} {sym} ({mode}) -> {fill}", job=key)
        return out

    def status(self) -> Dict[str, Any]:
        """For the dashboard: mode, each desk's kill-rule progress, last votes, headlines collected (cached 60 s)."""
        t, cached = self._status_cache
        now = datetime.now(timezone.utc)
        if cached is not None and t and (now - t).total_seconds() < 60:
            return {**cached, "last": self._last_votes(), "feed": list(self.feed)[:25]}
        desks = {}
        n_head = 0
        for sym in self.symbols:
            for desk, x in self.desks.items():
                res = paper_results(self.events_path, self.key(sym, desk))
                desks[f"{sym} {desk}"] = {"symbol": sym, "desk": desk, "setup": x["setup"], "tf": x["tf"],
                                          "key": self.key(sym, desk), "agents": [a.upper() for a in x["agents"]],
                                          "kill_rule": kill_rule(res, self.started(sym, desk), now),
                                          "paper_account": paper_account(res, self.cfg.paper_balance,
                                                                         self.cfg.paper_risk_percent,
                                                                         self.cfg.paper_currency)}
            hp = self.headline_path(sym)
            if os.path.exists(hp):
                with open(hp, encoding="utf-8") as f:
                    n_head += sum(1 for _ in f)
        if self.btc:
            desks.update(self.btc.status())
        out = {"mode": self.cfg.mode, "symbols": list(self.symbols) + (["BTCUSD"] if self.btc else []), "desks": desks, "headlines_logged": n_head,
               "headlines_pending": sum(len(r.pending) for r in self.headlines.values()) if self.headlines else 0,
               "rule": f"After {KILL_DAYS} trading days: below {KILL_MIN_R:+.2f}R per trade or t below {KILL_MIN_T} "
                       "= switch off for good, no tuning"}
        self._status_cache = (now, out)
        return {**out, "last": self._last_votes(), "feed": list(self.feed)[:25]}
    def _last_votes(self) -> Dict[str, Any]:
        return {d: {"candle": x["candle"], "symbol": x.get("symbol"), "filled": bool(x.get("order")),
                    "direction": x["results"][0].data.get("direction"),
                    "chief": x["chief"].verdict, "reason": x["chief"].reason,
                    "votes": [{"agent": r.agent, "verdict": r.verdict, "reason": r.reason} for r in x["results"]]}
                for d, x in {**self.last, **(self.btc.last if self.btc else {})}.items()}


# ------------------------------------------------------------------ manual test
if __name__ == "__main__":
    import pickle
    import sys
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    from scalpforge.config import ROOT, Settings

    s = Settings.load()
    cfg = DeskConfig.from_env()
    try:                                                # live MT5 if it is open, else the cached candles
        from scalpforge import mt5_link
        mt5_link.configure(s)
        data = mt5_link.rates(cfg.symbol, "M5", 2000, s).iloc[:-1].reset_index(drop=True)
        meta, acc = mt5_link.symbol_meta(cfg.symbol, s), mt5_link.account()
        print("Using live MT5 candles")
    except Exception as e:  # noqa: BLE001
        with open(os.path.join(ROOT, "state", "cache", f"{cfg.symbol}_M5.pkl"), "rb") as f:
            data = pickle.load(f)[0].reset_index(drop=True)
        meta = {"point": 0.01, "tick_size": 0.01, "tick_value": 1.0, "volume_step": 0.01, "volume_min": 0.01}
        acc = {"trade_mode": "DEMO", "balance": 90.0, "equity": 90.0}
        print(f"MT5 not available ({e}); using cached candles and a $90 demo account")
    headlines = fetch_headlines(cfg.feeds, cfg.news_hours)
    print(f"Headlines in the last {cfg.news_hours:g} h: {len(headlines)} (feeds: {', '.join(cfg.feeds)})")
    # Walk the last 100 closed candles as if each had just closed (needs ~1 day of history before them).
    for i in range(len(data) - 100, len(data)):
        window = data.iloc[max(0, i - 399): i + 1].reset_index(drop=True)
        c = float(window["close"].iloc[-1])
        ctx = {"symbol": cfg.symbol, "account": acc, "meta": meta, "tick": {"bid": c, "ask": c + 0.34},
               "positions": [], "day_start_balance": acc["balance"], "losses_today": 0}
        d = run_pipeline(window, ctx, replace(cfg, mode="paper"), s, headlines=headlines)
        if d["results"][0].verdict == APPROVE:
            votes = " | ".join(f"{r.agent}:{r.verdict}" for r in d["results"])
            print(f"{d['candle']}  {votes}  => CHIEF {d['chief'].verdict}: {d['chief'].reason}")
    print("Done (nothing was sent to MT5).")
