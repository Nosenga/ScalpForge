"""
The scalping loop. Runs in a background thread started by the dashboard.

Every POLL_SECONDS, for each entry in STRATEGIES ("strategy:SYMBOL:TF"):
1. Read the last 400 CLOSED candles from MT5 (the forming candle is dropped).
2. When a new candle has closed, compute the strategy's signal on it with the
   parameters the backtest picked for that combination (reports/backtest.csv),
   or the default ones if it has none.
3. A signal becomes a market order only if risk_guard allows it (kill switch,
   TRADING_ENABLED, DEMO, lot cap, max positions, daily loss, SL, spread).
   Otherwise it is logged as "watch" so you can see what it would have done.
4. Open ScalpForge trades older than the backtest's max hold are closed, as in
   the backtest.
5. If today's loss reaches MAX_DAILY_LOSS_PERCENT, the kill switch is turned on
   and every ScalpForge position is closed.
"""

import csv
import json
import os
import threading
import time
from collections import deque
from datetime import datetime, timezone

from . import ml_filter, mt5_link
from .config import REPORTS_DIR, STATE_DIR, Settings, kill_switch_on, set_kill_switch
from .research import DEFAULT, MAX_HOLD
from .strategies import STRATEGIES, signals

TF_MINUTES = {"M1": 1, "M5": 5}


def _now():
    return datetime.now(timezone.utc)


def backtest_params() -> dict:
    """{"strategy:SYMBOL:TF": {"params":..., "candidate": bool, "test_avg_r":...}} from the last research run."""
    path = os.path.join(REPORTS_DIR, "backtest.csv")
    out = {}
    if not os.path.exists(path):
        return out
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            out[f"{r['strategy']}:{r['symbol']}:{r['tf']}"] = {
                "params": json.loads(r["params"]), "candidate": r["candidate"] == "True",
                "test_avg_r": float(r["test_avg_r"]), "test_trades": int(r["test_trades"])}
    return out


class Bot:
    def __init__(self):
        self.settings = Settings.load()
        self.events = deque(maxlen=300)
        self.running = False
        self.last_error = ""
        self.last_bar = {}
        self.jobs = []
        self._thread = None
        self._stop = threading.Event()
        self.ml = None
        self.ml_state = "off"
        self._load_jobs()
        self._load_ml()

    # ------------------------------------------------------------ setup
    def _load_jobs(self):
        bt = backtest_params()
        self.jobs = []
        for key in self.settings.strategies:
            parts = key.split(":")
            if len(parts) != 3 or parts[0] not in STRATEGIES or parts[2].upper() not in TF_MINUTES:
                self.log("error", f"Ignored bad STRATEGIES entry '{key}' (use strategy:SYMBOL:M1|M5)")
                continue
            name, sym, tf = parts[0], parts[1].upper(), parts[2].upper()
            k = f"{name}:{sym}:{tf}"
            info = bt.get(k, {})
            self.jobs.append({"key": k, "strategy": name, "symbol": sym, "tf": tf,
                              "params": info.get("params", dict(DEFAULT)),
                              "candidate": info.get("candidate", False),
                              "test_avg_r": info.get("test_avg_r"), "test_trades": info.get("test_trades")})
            if not info.get("candidate"):
                self.log("warn", f"{k} did NOT pass the held-out backtest; on a demo account this is a forward test only")

    def _load_ml(self):
        if not self.settings.ml_filter:
            return
        self.ml = ml_filter.load_live_model()
        if self.ml is None:
            self.ml_state = "refused"
            self.log("warn", "ML_FILTER=true ignored: the ML filter did not pass its held-out test "
                             "(see reports/ml_filter.md), so no model is saved")
        else:
            self.ml_state = "on"
            self.log("info", f"ML filter on: signals scoring below {self.ml['threshold']:.3f} are skipped")

    def log(self, kind: str, msg: str, **extra):
        e = {"time": _now().isoformat(timespec="seconds"), "kind": kind, "msg": msg, **extra}
        self.events.appendleft(e)
        os.makedirs(STATE_DIR, exist_ok=True)
        with open(os.path.join(STATE_DIR, "events.jsonl"), "a", encoding="utf-8") as f:
            f.write(json.dumps(e) + "\n")

    # ------------------------------------------------------------ control
    def start(self):
        if self.running:
            return
        self._stop.clear()
        self.running = True
        self._thread = threading.Thread(target=self._loop, name="scalpforge-bot", daemon=True)
        self._thread.start()
        self.log("info", f"Bot started with {len(self.jobs)} strategy job(s); "
                         f"trading {'ON (demo only)' if self.settings.trading_enabled else 'OFF (watch only)'}")

    def stop(self):
        self._stop.set()
        self.running = False
        self.log("info", "Bot stopped")

    def kill(self, reason: str = "Kill switch pressed"):
        set_kill_switch(True, reason)
        try:
            res = mt5_link.close_all(self.settings)
            self.log("kill", f"{reason}: closed {len(res['closed'])} position(s)"
                             + (f", failed {res['errors']}" if res["errors"] else ""))
        except Exception as e:  # noqa: BLE001
            self.log("error", f"{reason}, but closing positions failed: {e}")

    # ------------------------------------------------------------ loop
    def _loop(self):
        while not self._stop.is_set():
            try:
                self._tick()
                self.last_error = ""
            except Exception as e:  # noqa: BLE001
                if str(e) != self.last_error:
                    self.log("error", str(e))
                self.last_error = str(e)
            self._stop.wait(self.settings.poll_seconds)

    def _tick(self):
        s = self.settings
        acc = mt5_link.account()
        # daily loss stop
        start_bal = mt5_link.day_start_balance(acc, s)
        if start_bal > 0 and not kill_switch_on():
            loss = (start_bal - acc["equity"]) / start_bal * 100
            if loss >= s.max_daily_loss_pct:
                self.kill(f"Daily loss stop ({loss:.2f}% >= {s.max_daily_loss_pct}%)")
                return
        self._time_exits()
        for job in self.jobs:
            self._run_job(job)

    def _time_exits(self):
        now = _now()
        for p in mt5_link.positions(self.settings):
            job = next((j for j in self.jobs if p["comment"].startswith(self._tag(j))), None)
            if job is None:
                continue
            held_min = (now - datetime.fromisoformat(p["opened"])).total_seconds() / 60
            if held_min >= MAX_HOLD[job["tf"]] * TF_MINUTES[job["tf"]]:
                ok = mt5_link.close_position(p, self.settings, "SF time exit")
                self.log("exit" if ok else "error", f"Time exit {p['our_symbol']} #{p['ticket']}"
                         + ("" if ok else " FAILED"), profit=p["profit"])

    @staticmethod
    def _tag(job):
        short = {"ema_pullback": "EMAPB", "bb_revert": "BBREV", "donchian_break": "DONCH",
                 "rsi2_trend": "RSI2", "london_orb": "ORB"}[job["strategy"]]
        return f"SF {short} {job['tf']}"

    def _run_job(self, job):
        s = self.settings
        df = mt5_link.rates(job["symbol"], job["tf"], 400, s).iloc[:-1]   # drop the forming candle
        if len(df) < 250:
            return
        bar_time = df["time"].iloc[-1]
        if self.last_bar.get(job["key"]) == bar_time:
            return
        first_look = job["key"] not in self.last_bar
        self.last_bar[job["key"]] = bar_time
        if first_look:
            return                       # never act on a candle that closed before the bot started
        p = job["params"]
        sig = signals(df.reset_index(drop=True), job["strategy"], p["sl_atr"], p["rr"], p["session"]).iloc[-1]
        if sig["signal"] == 0:
            return
        action = "BUY" if sig["signal"] > 0 else "SELL"
        meta = mt5_link.symbol_meta(job["symbol"], s)
        if self.ml is not None:
            p_win = ml_filter.score(self.ml, df.reset_index(drop=True), meta["point"], job["symbol"],
                                    job["strategy"], int(sig["signal"]), float(sig["sl"]))
            if p_win < self.ml["threshold"]:
                self.log("skip", f"{job['key']} {action}: ML score {p_win:.2f} below {self.ml['threshold']:.2f}")
                return
        spread = meta["spread"]
        if spread * meta["point"] > p.get("spread_frac", 1.0) * sig["sl"]:
            self.log("skip", f"{job['key']} {action}: spread {spread} pts too wide for this setup")
            return
        if not s.trading_enabled or kill_switch_on():
            self.log("watch", f"{job['key']} would {action} (SL {sig['sl']:.5g}, TP {sig['tp']:.5g}); "
                              f"not sent: {'kill switch on' if kill_switch_on() else 'trading off'}")
            return
        res = mt5_link.place_order(job["symbol"], action, s.lot, float(sig["sl"]), float(sig["tp"]), s,
                                   comment=self._tag(job))
        if res["success"]:
            self.log("order", f"{job['key']} {action} {res['lots']} @ {res['price']} SL {res['sl']} TP {res['tp']}",
                     ticket=res["ticket"])
        else:
            self.log("refused", f"{job['key']} {action}: {res['reason']}")
