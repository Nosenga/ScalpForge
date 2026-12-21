"""
Modified Blues Chaser on paper: does picking the direction beat a coin flip?

Two pretend accounts of R500 each (never an MT5 order), trading gold at the same moments with the same
target, stop, spread and slippage. Only the direction differs:
- "bands": when a closed M1 candle ends more than 2.5 sigma outside the 20-candle Bollinger band, bet on
  the snapback (below the band buy, above it sell);
- "coin":  same moment, random direction. This is the control: if "bands" can't beat it, the bands
  add nothing.

Rules are frozen so the result means something: target $0.50, stop $5 (Blues Chaser's own exits), 0.01 lot,
one trade at a time per account. Entries and stops pay the live spread plus the measured slippage
(reports/cost_model.json); targets fill at their price. Swap is ignored (trades last minutes).
When an account can't afford one more stop loss it is blown: it is counted and starts again with R500,
so the per-trade average keeps building.
State: state/blues_paper.json. Runs only while the bot runs.
"""

import json
import os
import random
import threading
import time
from datetime import datetime, timezone

from . import costs, mt5_link
from .config import STATE_DIR

PATH = os.path.join(STATE_DIR, "blues_paper.json")
SYMBOL, START, LOT, TARGET, STOP, SIGMA = "XAUUSD", 500.0, 0.01, 0.5, 5.0, 2.5
CHECK_SECONDS = 1.0
GAP_SECONDS = 180          # not watched for this long with a trade open: void it, we can't know what it hit
NAMES = {"bands": "Bands pick the direction", "coin": "Coin flip (control)"}


def _new():
    return {"balance": START, "blown": 0, "trades": 0, "wins": 0, "sum_r": 0.0, "sum_r2": 0.0, "pnl": 0.0, "void": 0,
            "open": None, "recent": []}


def band_side(closes) -> int:
    """+1 / -1 when the last close is beyond SIGMA below / above the 20-candle mean, else 0."""
    c = [float(x) for x in closes[-20:]]
    if len(c) < 20:
        return 0
    mid = sum(c) / 20
    sd = (sum((x - mid) ** 2 for x in c) / 20) ** 0.5
    if sd <= 0:
        return 0
    z = (c[-1] - mid) / sd
    return 1 if z < -SIGMA else -1 if z > SIGMA else 0


class BluesPaper:
    def __init__(self, bot, rng=None):
        self.bot, self.rng = bot, rng or random.Random()
        self.lock = threading.Lock()
        self.last_bar = None
        self.next_check = self.next_rates = self.last_save = 0.0
        self.error = ""
        self.started, self.seen, self.accounts = None, None, {k: _new() for k in NAMES}
        try:
            with open(PATH, encoding="utf-8") as f:
                d = json.load(f)
            self.started, self.seen = d["started"], d["seen"]
            self.accounts = {k: {**_new(), **d["accounts"][k]} for k in NAMES}
        except (OSError, ValueError, KeyError, TypeError):
            pass
        self.slip = float((costs.load().get(SYMBOL) or {}).get("slip") or 0.0)

    def _save(self):
        os.makedirs(STATE_DIR, exist_ok=True)
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"started": self.started, "seen": self.seen, "accounts": self.accounts}, f, indent=1)
        os.replace(tmp, PATH)
        self.last_save = time.monotonic()

    # ---------------------------------------------------------------- trading
    def step(self):
        """Called from the Blues Chaser thread. Looks at the price once a second, at candles once a minute."""
        if not self.bot.running or time.monotonic() < self.next_check:
            return
        self.next_check = time.monotonic() + CHECK_SECONDS
        s = self.bot.settings
        q = mt5_link.tick(SYMBOL, s)
        now = time.time()
        with self.lock:
            changed = self._watch(q, now)
            self.seen = now
        side = 0
        if time.monotonic() >= self.next_rates:
            df = mt5_link.rates(SYMBOL, "M1", 30, s).iloc[:-1]            # closed candles only
            bar = df["time"].iloc[-1]
            if bar != self.last_bar:
                side = band_side(df["close"].tolist()) if self.last_bar is not None else 0
                self.last_bar = bar
                self.next_rates = time.monotonic() + max(1.0, 60.5 - now % 60)
            else:
                self.next_rates = time.monotonic() + 2                     # new candle not there yet, or market closed
        if side:
            m = mt5_link.symbol_meta(SYMBOL, s)
            per_price = LOT * m["tick_value"] / m["tick_size"]             # account money per $1 of gold
            with self.lock:
                self._open("bands", side, q, per_price)
                self._open("coin", self.rng.choice((1, -1)), q, per_price)
            changed = True
        has_open = any(a["open"] for a in self.accounts.values())
        if changed or (has_open and time.monotonic() - self.last_save > 30):
            with self.lock:
                self._save()

    def _open(self, name, side, q, per_price):
        a = self.accounts[name]
        if a["open"]:
            return
        if a["balance"] < STOP * per_price:                               # can't cover one more stop
            a["blown"] += 1
            a["balance"] = START
            self.bot.log("info", f"Blues paper account \"{NAMES[name]}\" is blown (#{a['blown']}); "
                                 f"starting again with R{START:g}")
        self.started = self.started or datetime.now(timezone.utc).isoformat(timespec="seconds")
        entry = (q["ask"] if side == 1 else q["bid"]) + side * self.slip
        a["open"] = {"side": side, "entry": round(entry, 3), "sl": round(entry - side * STOP, 3),
                     "tp": round(entry + side * TARGET, 3), "per_price": per_price,
                     "time": datetime.now(timezone.utc).isoformat(timespec="seconds")}

    def _watch(self, q, now) -> bool:
        changed = False
        for a in self.accounts.values():
            t = a["open"]
            if not t:
                continue
            if self.seen and now - self.seen > GAP_SECONDS:
                a["open"], changed = None, True
                a["void"] += 1
                continue
            side = t["side"]
            px = q["bid"] if side == 1 else q["ask"]
            if (px - t["sl"]) * side <= 0:
                out, why = px - side * self.slip, "stop"
            elif (px - t["tp"]) * side >= 0:
                out, why = t["tp"], "target"
            else:
                continue
            move = (out - t["entry"]) * side
            r, money = move / STOP, move * t["per_price"]
            a["trades"] += 1
            a["wins"] += money > 0
            a["sum_r"] += r
            a["sum_r2"] += r * r
            a["pnl"] += money
            a["balance"] = round(a["balance"] + money, 2)
            a["recent"] = [{"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                            "action": "BUY" if side == 1 else "SELL", "entry": t["entry"], "exit": round(out, 3),
                            "why": why, "money": round(money, 2), "balance": a["balance"]}, *a["recent"]][:20]
            a["open"], changed = None, True
        return changed

    # ---------------------------------------------------------------- dashboard
    def reset(self):
        with self.lock:
            self.accounts, self.started = {k: _new() for k in NAMES}, None
            self._save()

    @staticmethod
    def _avg(a):
        """(average R, half-width of its 95% range) or (None, None)"""
        n = a["trades"]
        if n < 2:
            return (a["sum_r"] / n if n else None), None
        m = a["sum_r"] / n
        return m, 1.96 * (max(0.0, a["sum_r2"] / n - m * m) / (n - 1)) ** 0.5

    def status(self) -> dict:
        with self.lock:
            out, av = [], {}
            for k, a in self.accounts.items():
                m, h = av[k] = self._avg(a)
                out.append({"key": k, "name": NAMES[k], "balance": round(a["balance"], 2), "start": START, "blown": a["blown"],
                            "trades": a["trades"], "win_pct": round(100 * a["wins"] / a["trades"], 1) if a["trades"] else None,
                            "avg_r": None if m is None else round(m, 3), "range": None if h is None else round(h, 3),
                            "pnl": round(a["pnl"], 2), "void": a["void"], "open": a["open"], "recent": a["recent"][:8]})
            (b, bh), (c, ch) = av["bands"], av["coin"]
            n = min(a["trades"] for a in self.accounts.values())
            if n < 200:
                verdict = f"Too early to say: {n} of 200 trades"
            else:
                sure = (bh ** 2 + ch ** 2) ** 0.5
                verdict = ("The bands make money" if b - bh > 0 else
                           "The bands beat the coin flip, but still don't clearly make money" if b - c > sure else
                           "No edge so far: the bands do no better than a coin flip")
            return {"accounts": out, "verdict": verdict, "started": self.started, "error": self.error,
                    "rules": {"symbol": SYMBOL, "sigma": SIGMA, "target": TARGET, "stop": STOP, "lot": LOT}}
