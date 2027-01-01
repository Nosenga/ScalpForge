"""
AI helpers for ScalpForge (Jan 2027 overhaul). Everything here is optional: with no key, no internet or
SCALPFORGE_AI=off, ScalpForge works exactly the same, just without the AI notes.

1. News sit-out (no AI needed): the free weekly economic calendar (ForexFactory's public JSON). Around a
   high-impact event for a market's currencies (30 min before to 30 min after) new entries are skipped.
   In Relaxed mode those skipped signals still become paper trades, so the rule gets scored too.
2. Pre-trade check (AI): every signal is described to a free LLM (Groq), which answers take or skip. The
   answer never blocks anything: the trade happens (or is paper-traded) either way, and the Results table
   scores "AI said take" against "AI said skip". Only if the AI's skips turn out to be the losers is it
   worth letting it veto trades.
3. Daily journal (AI optional): a plain-English review of the last 24 hours, written at 21:00 South Africa
   time (or from the dashboard). Numbers come from the log; the LLM only adds the commentary.

Stops, lot sizes and risk limits are in code and can't be changed by anything in this file.
The key is AI_DESK_LLM_KEY in .env (the same free Groq key the AI Desk uses). It is never logged.
"""
import json
import os
import re
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone

from .config import STATE_DIR

CAL_URL = "https://nfs.faireconomy.media/ff_calendar_thisweek.json"
CAL_PATH = os.path.join(STATE_DIR, "news_calendar.json")
JOURNAL_DIR = os.path.join(STATE_DIR, "journal")
CURRENCIES = {"XAUUSD": ("USD",), "USA100": ("USD",), "GER40": ("EUR", "USD")}
SIT_OUT = timedelta(minutes=30)
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"


def _enabled() -> bool:
    return os.getenv("SCALPFORGE_AI", "on").strip().lower() != "off"


def _key() -> str:
    return os.getenv("AI_DESK_LLM_KEY", "").strip()


def model() -> str:
    return os.getenv("SCALPFORGE_AI_MODEL", "openai/gpt-oss-20b").strip()


def llm(prompt: str, max_tokens: int = 400, poster=None):
    """One chat reply from Groq's free tier, or None on any problem (no key, offline, rate limit)."""
    if not _enabled() or not _key():
        return None
    body = {"model": model(), "messages": [{"role": "user", "content": prompt}], "temperature": 0,
            "max_completion_tokens": max_tokens}
    if model().startswith("openai/gpt-oss"):
        body["reasoning_effort"] = "low"
    poster = poster or (lambda b: json.loads(urllib.request.urlopen(urllib.request.Request(
        GROQ_URL, data=json.dumps(b).encode(), headers={"Content-Type": "application/json", "User-Agent": "scalpforge",
                                                         "Authorization": "Bearer " + _key()}), timeout=12).read()))
    try:
        return (poster(body)["choices"][0]["message"]["content"] or "").strip() or None
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ 1. news sit-out
class News:
    def __init__(self, fetch=None):
        self.fetch = fetch or (lambda: json.loads(urllib.request.urlopen(urllib.request.Request(
            CAL_URL, headers={"User-Agent": "Mozilla/5.0"}), timeout=15).read()))
        self.events, self.loaded, self.error = [], 0.0, ""
        try:
            with open(CAL_PATH, encoding="utf-8") as f:
                d = json.load(f)
            self.events, self.loaded = d["events"], d["loaded"]
        except (OSError, ValueError, KeyError):
            pass

    def refresh(self, force=False):
        """Reload the week's calendar every 3 hours (a failed reload keeps the last good copy)."""
        if not force and time.time() - self.loaded < 3 * 3600:
            return
        self.loaded = time.time()
        try:
            raw = self.fetch()
            self.events = [{"title": e["title"], "currency": e["country"], "time": e["date"], "impact": e["impact"]}
                           for e in raw if e.get("impact") == "High"]
            self.error = ""
            os.makedirs(STATE_DIR, exist_ok=True)
            with open(CAL_PATH, "w", encoding="utf-8") as f:
                json.dump({"events": self.events, "loaded": self.loaded}, f)
        except Exception as e:  # noqa: BLE001
            self.error = f"calendar not loaded: {type(e).__name__}"

    def _times(self, symbol):
        cur = CURRENCIES.get(symbol, ("USD",))
        for e in self.events:
            if e["currency"] in cur:
                try:
                    yield datetime.fromisoformat(e["time"]).astimezone(timezone.utc), e
                except ValueError:
                    continue

    def blocked(self, symbol, now=None):
        """The high-impact event this market should sit out for right now, or None."""
        now = now or datetime.now(timezone.utc)
        for t, e in self._times(symbol):
            if abs(t - now) <= SIT_OUT:
                return f"{e['currency']} {e['title']} at {t:%H:%M} UTC"
        return None

    def upcoming(self, symbol, now=None, hours=3):
        now = now or datetime.now(timezone.utc)
        return [f"{e['currency']} {e['title']} at {t:%a %H:%M} UTC" for t, e in sorted(self._times(symbol), key=lambda x: x[0])
                if now - SIT_OUT <= t <= now + timedelta(hours=hours)]

    def status(self):
        now = datetime.now(timezone.utc)
        nxt = sorted(((t, e) for sym in CURRENCIES for t, e in self._times(sym) if t >= now - SIT_OUT), key=lambda x: x[0])
        seen, out = set(), []
        for t, e in nxt:
            k = (t, e["title"], e["currency"])
            if k not in seen:
                seen.add(k)
                out.append({"time": t.isoformat(), "event": f"{e['currency']} {e['title']}"})
        return {"next": out[:6], "sitting_out": {s: self.blocked(s, now) for s in CURRENCIES if self.blocked(s, now)},
                "error": self.error, "events_this_week": len(self.events)}


# ------------------------------------------------------------------ 2. pre-trade check
def pre_trade(job_key, about, action, candles, news, poster=None):
    """{'verdict': 'take'|'skip', 'why': ...} from the LLM, or None. Advisory only: nothing here blocks a trade."""
    rows = "\n".join(f"{c['time']} O{c['open']:.5g} H{c['high']:.5g} L{c['low']:.5g} C{c['close']:.5g}" for c in candles[-12:])
    prompt = (f"You review scalping signals. Strategy {job_key}: {about}\nSignal: {action}.\n"
              f"Last candles (UTC):\n{rows}\nHigh-impact news in the next 3 hours: {', '.join(news) or 'none'}.\n"
              "Would an experienced scalper take this trade? Reply with JSON only: "
              '{"verdict": "take" or "skip", "why": "under 15 words"}')
    txt = llm(prompt, 300, poster)
    m = re.search(r"\{.*\}", txt or "", re.S)
    try:
        d = json.loads(m.group()) if m else None
    except ValueError:
        d = None
    if not d or d.get("verdict") not in ("take", "skip"):
        return None
    return {"verdict": d["verdict"], "why": str(d.get("why", ""))[:120]}


# ------------------------------------------------------------------ 3. daily journal
def _day_numbers(events, since):
    closed, skipped, opened = [], 0, 0
    for e in events:
        if e.get("time", "") < since:
            continue
        k = e.get("kind")
        if k in ("exit", "paper_exit") and e.get("r") is not None:
            closed.append(e)
        elif k == "skip":
            skipped += 1
        elif k in ("order", "paper"):
            opened += 1
    real = [e for e in closed if e["kind"] == "exit"]
    paper = [e for e in closed if e["kind"] == "paper_exit"]
    summ = lambda xs: (len(xs), sum(float(x["r"]) > 0 for x in xs), round(sum(float(x["r"]) for x in xs), 2))  # noqa: E731
    by = {}
    for e in closed:
        b = by.setdefault(e.get("job") or "?", [0, 0.0])
        b[0] += 1
        b[1] += float(e["r"])
    return {"real": summ(real), "paper": summ(paper), "skipped": skipped, "opened": opened,
            "by_job": sorted(((k, n, round(r, 2)) for k, (n, r) in by.items()), key=lambda x: x[2]),
            "profit": round(sum(float(e.get("profit") or 0) for e in real), 2)}


def write_journal(events, now=None, poster=None):
    """Write state/journal/YYYY-MM-DD.md for the last 24 hours and return its text."""
    now = now or datetime.now(timezone.utc)
    since = (now - timedelta(hours=24)).isoformat()
    n = _day_numbers(events, since)
    (rn, rw, rr), (pn, pw, pr) = n["real"], n["paper"]
    lines = [f"# ScalpForge journal, {now:%A %d %B %Y}", "",
             f"- Real demo trades closed: {rn} ({rw} won), {rr:+.2f}R, {n['profit']:+.2f} account currency",
             f"- Paper trades closed: {pn} ({pw} won), {pr:+.2f}R",
             f"- Signals skipped by filters: {n['skipped']}; trades opened (real + paper): {n['opened']}"]
    if n["by_job"]:
        lines += ["", "| Job | Closed | R |", "|---|---|---|"] + [f"| {k} | {c} | {r:+.2f} |" for k, c, r in n["by_job"]]
    facts = "\n".join(lines)
    review = None
    if rn + pn:
        review = llm("You are a calm trading coach. In under 120 words, in plain English, review this scalping bot's last "
                     "24 hours. Point out what lost most, whether it was a small sample, and one practical thing to watch. "
                     "No hype, no advice to risk more.\n\n" + facts, 500, poster)
    text = facts + "\n\n## Review\n\n" + (review or ("No AI review (no key, offline or AI off). " if rn + pn else "")
                                           + ("" if rn + pn else "Nothing closed in the last 24 hours."))
    os.makedirs(JOURNAL_DIR, exist_ok=True)
    with open(os.path.join(JOURNAL_DIR, f"{now:%Y-%m-%d}.md"), "w", encoding="utf-8") as f:
        f.write(text + "\n")
    return text


def latest_journal():
    try:
        files = sorted(f for f in os.listdir(JOURNAL_DIR) if f.endswith(".md"))
    except OSError:
        return None
    if not files:
        return None
    with open(os.path.join(JOURNAL_DIR, files[-1]), encoding="utf-8") as f:
        return {"day": files[-1][:-3], "text": f.read()}


class AIRunner:
    """Background thread: calendar refresh, journal at 19:00 UTC (21:00 South Africa), and pre-trade checks
    queued by the bot loop so a slow LLM never holds up trading."""

    def __init__(self, bot):
        self.bot = bot
        self.news = News()
        self.checks = {"take": 0, "skip": 0, "failed": 0}
        self._q, self._lock, self._stop = [], threading.Lock(), threading.Event()
        self._journal_day = None
        self.thread = None

    def start(self):
        if self.thread is None:
            self.thread = threading.Thread(target=self._run, name="scalpforge-ai", daemon=True)
            self.thread.start()

    def ask(self, paper_trade, job_key, about, action, candles, symbol):
        """Queue a pre-trade check; its answer is written onto the open paper trade when it arrives."""
        if _enabled() and _key():
            with self._lock:
                self._q.append((paper_trade, job_key, about, action, candles, self.news.upcoming(symbol)))

    def _run(self):
        while not self._stop.wait(2):
            try:
                self.news.refresh()
                with self._lock:
                    q, self._q = self._q, []
                for trade, key, about, action, candles, news in q:
                    res = pre_trade(key, about, action, candles, news)
                    if res is None:
                        self.checks["failed"] += 1
                        continue
                    self.checks[res["verdict"]] += 1
                    trade["ai"] = res["verdict"]
                    self.bot.log("info", f"AI pre-trade check, {key} {action}: {res['verdict']} ({res['why']})")
                now = datetime.now(timezone.utc)
                if now.hour == 19 and self._journal_day != now.date():
                    self._journal_day = now.date()
                    self.journal()
            except Exception as e:  # noqa: BLE001
                self.news.error = str(e)

    def journal(self):
        path = os.path.join(STATE_DIR, "events.jsonl")
        events = []
        try:
            with open(path, encoding="utf-8") as f:
                for line in f:
                    try:
                        events.append(json.loads(line))
                    except ValueError:
                        pass
        except OSError:
            pass
        text = write_journal(events)
        try:
            from html import escape
            self.bot.tg.send("📓 " + escape(text[:3500]), kind="result")
        except Exception:  # noqa: BLE001
            pass
        return text

    def shutdown(self):
        self._stop.set()

    def status(self):
        return {"enabled": _enabled(), "key": bool(_key()), "model": model(), "checks": dict(self.checks),
                "news": self.news.status(), "journal": latest_journal()}
