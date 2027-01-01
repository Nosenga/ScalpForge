"""
Gold evening drift, PAPER ONLY (from the Jan 2027 scalping research).

Buy gold at 18:15 New York time, sell at 21:00 New York time, Sunday to Thursday evenings. Long only,
no indicators, nothing tuned. Tested without a stop, so it is scored in % of price, not in R:
backtest (hourly 18:00-21:00, 2,181 nights since 2018) +0.031% a night before costs, +0.007% after.
Judge after 60 nights, and even then expect it to prove little.

This module can't send orders: it imports nothing that trades, and it isn't a strategy key, so it can't be
put on the trading list. Fills: buy at the ask + measured slippage, sell at the bid - slippage.
If ScalpForge wasn't running by 18:30 NY the night is skipped; if it missed 21:00 by more than 30 min the
night is void (we can't know the 21:00 price). State: state/gold_evening.json.
"""
import json
import os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import costs, mt5_link
from .config import STATE_DIR

PATH = os.path.join(STATE_DIR, "gold_evening.json")
SYMBOL = "XAUUSD"
NY = ZoneInfo("America/New_York")
BUY_AT, SELL_AT = (18, 15), (21, 0)
LATE_ENTRY, LATE_EXIT = timedelta(minutes=15), timedelta(minutes=30)
EVENINGS = {6, 0, 1, 2, 3}          # Sunday..Thursday (Monday = 0)
JUDGE_AFTER = 60


class GoldEvening:
    def __init__(self, bot):
        self.bot = bot
        self.d = {"nights": [], "open": None, "skipped": 0, "void": 0}
        try:
            with open(PATH, encoding="utf-8") as f:
                self.d.update(json.load(f))
        except (OSError, ValueError):
            pass
        self.slip = float((costs.load().get(SYMBOL) or {}).get("slip") or 0.0)
        self.error = ""

    def _save(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.d, f, indent=1)
        os.replace(tmp, PATH)

    @staticmethod
    def _at(ny_now, hm):
        return ny_now.replace(hour=hm[0], minute=hm[1], second=0, microsecond=0)

    def step(self, now=None, quote=None):
        now = now or datetime.now(timezone.utc)
        ny = now.astimezone(NY)
        day = ny.date().isoformat()
        o = self.d["open"]
        if o:
            sell = datetime.fromisoformat(o["sell_at"])
            if now < sell:
                return
            if now - sell > LATE_EXIT:
                self.d["void"] += 1
                self.d["open"] = None
                self.bot.log("info", f"Gold evening (paper): night of {o['day']} void, ScalpForge wasn't running at 21:00 NY")
                return self._save()
            q = quote or mt5_link.tick(SYMBOL, self.bot.settings)
            out = q["bid"] - self.slip
            net = 100 * (out - o["entry"]) / o["entry"]
            gross = 100 * ((q["bid"] + q["ask"]) / 2 - o["mid"]) / o["mid"]
            self.d["nights"].append({"day": o["day"], "entry": o["entry"], "exit": round(out, 3),
                                     "net_pct": round(net, 4), "gross_pct": round(gross, 4)})
            self.d["open"] = None
            self.bot.log("paper_exit", f"Gold evening (paper): sold at {out:.2f}, {net:+.3f}% after costs, "
                                       f"{gross:+.3f}% before", job="gold_evening:XAUUSD")
            return self._save()
        if ny.weekday() not in EVENINGS or any(n["day"] == day for n in self.d["nights"][-3:]):
            return
        buy = self._at(ny, BUY_AT)
        if ny < buy or self.d.get("last_day") == day:
            return
        self.d["last_day"] = day
        if ny - buy > LATE_ENTRY:
            self.d["skipped"] += 1
            return self._save()
        q = quote or mt5_link.tick(SYMBOL, self.bot.settings)
        entry = q["ask"] + self.slip
        self.d["open"] = {"day": day, "entry": round(entry, 3), "mid": (q["bid"] + q["ask"]) / 2,
                          "sell_at": self._at(ny, SELL_AT).astimezone(timezone.utc).isoformat()}
        self.bot.log("paper", f"Gold evening (paper): bought at {entry:.2f}, selling at 21:00 New York time "
                              "(watch-only, no order)", job="gold_evening:XAUUSD")
        self._save()

    def status(self):
        n = self.d["nights"]
        k = len(n)
        avg = lambda key: round(sum(x[key] for x in n) / k, 4) if k else None  # noqa: E731
        return {"nights": k, "judge_after": JUDGE_AFTER, "avg_net_pct": avg("net_pct"), "avg_gross_pct": avg("gross_pct"),
                "win_pct": round(100 * sum(x["net_pct"] > 0 for x in n) / k, 1) if k else None,
                "skipped": self.d["skipped"], "void": self.d["void"], "open": self.d["open"], "recent": n[-5:][::-1],
                "error": self.error,
                "verdict": (f"Too early: {k} of {JUDGE_AFTER} nights" if k < JUDGE_AFTER else
                            "Ahead after costs (still weak proof)" if avg("net_pct") > 0 else "Losing after costs")}
