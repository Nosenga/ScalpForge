"""
The scalping loop. Runs in a background thread started by the dashboard.

Every POLL_SECONDS, for each entry in STRATEGIES ("strategy:SYMBOL:TF"):
1. Read the last 400 CLOSED candles from MT5 (the forming candle is dropped).
2. When a new candle has closed, compute the strategy's signal on it with the
   parameters the backtest picked for that combination (reports/backtest.csv),
   or the default ones if it has none.
3. If the ML filter is on, skip signals it scores below its threshold.
4. A signal becomes a market order only if risk_guard allows it (kill switch,
   TRADING_ENABLED, DEMO, lot cap, max positions, daily loss, SL, spread).
   Otherwise it is logged as "watch" so you can see what it would have done.
5. Open ScalpForge trades older than the backtest's max hold are closed, as in
   the backtest.
6. If today's loss reaches MAX_DAILY_LOSS_PERCENT, the kill switch is turned on
   and every ScalpForge position is closed.
7. Trades opened and closed (with R), refusals, the kill switch and start/stop
   are sent to Telegram when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set.
"""

import csv
import json
import os
import threading
from collections import deque
from datetime import datetime, timedelta, timezone

from . import controls as ctl
from . import ml_filter, mt5_link
from . import notifier as tg
from . import strategy_select as ss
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
        mt5_link.configure(self.settings)   # optional auto-login from .env
        self.events = deque(maxlen=300)
        self.running = False
        self.last_error = ""
        self.last_bar = {}
        self.jobs = []
        self._thread = None
        self._stop = threading.Event()
        self.ml = None
        self.ml_state = "off"
        self.open_pos = None              # ticket -> position, to notice trades closing
        self.last_refusal = {}            # reason -> time, so Telegram is not spammed
        self.last_check = None            # heartbeat: when the loop last finished a pass
        self.last_eval = {}               # job -> {"candle": ..., "result": ...}
        self.controls = ctl.load(self.settings)   # dashboard trade settings (inside .env hard limits)
        self.tg = tg.Notifier(self.settings.telegram_token, self.settings.telegram_chat_id, self.log)
        self._load_jobs()
        self._load_ml()

    # ------------------------------------------------------------ setup
    def _load_jobs(self):
        bt = backtest_params()
        keys, self.strategy_source = ss.load(self.settings)
        jobs = []
        for key in keys:
            parts = key.split(":")
            if len(parts) != 3 or parts[0] not in STRATEGIES or parts[2].upper() not in TF_MINUTES:
                self.log("error", f"Ignored bad STRATEGIES entry '{key}' (use strategy:SYMBOL:M1|M5)")
                continue
            name, sym, tf = parts[0], parts[1].upper(), parts[2].upper()
            k = f"{name}:{sym}:{tf}"
            info = bt.get(k, {})
            jobs.append({"key": k, "strategy": name, "symbol": sym, "tf": tf,
                              "params": info.get("params", dict(DEFAULT)),
                              "candidate": info.get("candidate", False),
                              "test_avg_r": info.get("test_avg_r"), "test_trades": info.get("test_trades")})
            if not info.get("candidate"):
                self.log("warn", f"{k} did NOT pass the held-out backtest; on a demo account this is a forward test only")
        self.jobs = jobs                 # swapped in one step; the loop keeps iterating its old list safely

    def set_strategies(self, keys):
        """Apply and save the strategy list picked on the dashboard (already validated)."""
        old = {j["key"] for j in self.jobs}
        ss.save(keys)
        self._load_jobs()
        new = {j["key"] for j in self.jobs}
        added, removed = sorted(new - old), sorted(old - new)
        msg = ("Strategies changed: " + (f"on {', '.join(added)}" if added else "")
               + ("; " if added and removed else "") + (f"off {', '.join(removed)}" if removed else "")
               if added or removed else "Strategies saved (no change)")
        self.log("info", msg + ". Open trades keep their stop, target and time exit.")
        self.tg.send(tg.plain("🧩", f"{msg}\nRunning: {', '.join(sorted(new)) or 'none'}"))

    def _load_ml(self):
        if not self.settings.ml_filter:
            return
        self.ml = ml_filter.load_live_model(allow_experiment=self.settings.ml_experiment)
        if self.ml is None:
            self.ml_state = "refused"
            self.log("warn", "ML_FILTER=true ignored: the ML filter did not pass its held-out test "
                             "(see reports/ml_filter.md). Set ML_FILTER_EXPERIMENT=true to run it anyway on demo.")
        elif not self.ml["summary"].get("passed"):
            self.ml_state = "experiment"
            self.log("warn", f"ML filter EXPERIMENT: this model FAILED its held-out test and is running on demo "
                             f"on purpose. Signals scoring below {self.ml['threshold']:.3f} are skipped.")
        else:
            self.ml_state = "on"
            self.log("info", f"ML filter on: signals scoring below {self.ml['threshold']:.3f} are skipped")

    def set_controls(self, c):
        """Apply and save new dashboard trade settings (already validated)."""
        ctl.save(c)
        self.controls = c
        tp = f"{c.tp_pips:g} pips" if c.tp_pips else "strategy exit"
        msg = (f"Trade settings changed: lot {c.lot} (cap {c.lot_cap}), max {c.max_open} open, "
               f"{c.max_trades_day} trades/day, take profit {tp}")
        self.log("info", msg)
        self.tg.send(tg.plain("⚙️", msg))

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
        mode = "ON (demo only)" if self.settings.trading_enabled else "OFF (watch only)"
        self.log("info", f"Bot started with {len(self.jobs)} strategy job(s); trading {mode}")
        jobs = ", ".join(j["key"] for j in self.jobs) or "none"
        ml = {"on": "on", "experiment": "EXPERIMENT (failed held-out test)",
              "refused": "refused (did not pass)"}.get(self.ml_state, "off")
        self.tg.send(f"▶️ <b>Started</b>\nJobs: <code>{tg.escape(jobs)}</code>\nTrading: {mode}\nML filter: {ml}"
                     + ("\n🛑 Kill switch is ON" if kill_switch_on() else ""))

    def stop(self, reason: str = "paused on the dashboard"):
        self._stop.set()
        self.running = False
        self.log("info", f"Bot stopped ({reason})")
        self.tg.send(tg.plain("⏸", f"Stopped: {reason}"))

    def kill(self, reason: str = "Kill switch pressed"):
        set_kill_switch(True, reason)
        try:
            res = mt5_link.close_all(self.settings)
            msg = (f"{reason}: closed {len(res['closed'])} position(s)"
                   + (f", failed {res['errors']}" if res["errors"] else ""))
            self.log("kill", msg)
        except Exception as e:  # noqa: BLE001
            msg = f"{reason}, but closing positions failed: {e}"
            self.log("error", msg)
        self.tg.send(tg.plain("🛑", f"KILL SWITCH ON. {msg}. No new orders until you reset it on the dashboard."))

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
        self._watch_closes(acc)
        self._time_exits()
        for job in self.jobs:
            self._run_job(job)
        self.last_check = _now()

    def _watch_closes(self, acc):
        """Notice ScalpForge positions that closed (SL, TP, time exit, manual) and report them in R."""
        now = {p["ticket"]: p for p in mt5_link.positions(self.settings)}
        if self.open_pos is not None:
            for ticket, p in self.open_pos.items():
                if ticket in now:
                    continue
                info = mt5_link.closed_info(ticket)
                if not info:
                    continue
                side = 1 if p["action"] == "BUY" else -1
                risk = abs(p["entry"] - p["sl"]) if p["sl"] else 0
                r = (info["price"] - p["entry"]) * side / risk if risk else 0.0
                self.log("exit", f"Closed {p['action']} {p['our_symbol']} #{ticket} ({info['reason']}): "
                                 f"{r:+.2f}R, {info['profit']:+.2f} {acc['currency']}", profit=info["profit"], r=r)
                self.tg.send(tg.closed(p["our_symbol"], p["action"], p["entry"], info["price"], r,
                                       info["profit"], acc["currency"], info["reason"]))
        self.open_pos = now

    def _time_exits(self):
        now = _now()
        for p in mt5_link.positions(self.settings):
            tf = self._tf_from_comment(p.get("comment", ""))
            if tf is None:
                continue                 # not opened by a ScalpForge strategy
            held_min = (now - datetime.fromisoformat(p["opened"])).total_seconds() / 60
            if held_min >= MAX_HOLD[tf] * TF_MINUTES[tf]:
                ok = mt5_link.close_position(p, self.settings, "SF time exit")
                if not ok:
                    self.log("error", f"Time exit {p['our_symbol']} #{p['ticket']} FAILED")
                    self.tg.send(tg.plain("⚠️", f"Time exit FAILED for {p['our_symbol']} #{p['ticket']}"))

    @staticmethod
    def _tf_from_comment(comment: str):
        """'SF RSI2 M5 ...' -> 'M5'. Works even after the strategy was switched off on the dashboard."""
        parts = comment.split()
        if len(parts) >= 3 and parts[0] == "SF" and parts[2] in TF_MINUTES:
            return parts[2]
        return None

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
        candle = f"{bar_time:%Y-%m-%d %H:%M} UTC"
        sig = signals(df.reset_index(drop=True), job["strategy"], p["sl_atr"], p["rr"], "all").iloc[-1]
        if sig["signal"] == 0:
            self.last_eval[job["key"]] = {"candle": candle, "result": "no signal"}
            return
        action = "BUY" if sig["signal"] > 0 else "SELL"
        self.last_eval[job["key"]] = {"candle": candle, "result": f"{action} signal"}
        in_session = signals(df.reset_index(drop=True), job["strategy"], p["sl_atr"], p["rr"],
                             p["session"]).iloc[-1]["signal"] != 0
        if not in_session:
            self.log("skip", f"{job['key']} {action}: outside its trading hours ({p['session']}, "
                             f"candle {bar_time:%H:%M} UTC)")
            return
        meta = mt5_link.symbol_meta(job["symbol"], s)
        p_win = None
        if self.ml is not None:
            p_win = ml_filter.score(self.ml, df.reset_index(drop=True), meta["point"], job["symbol"],
                                    job["strategy"], int(sig["signal"]), float(sig["sl"]))
            if p_win < self.ml["threshold"]:
                self.log("skip", f"{job['key']} {action}: ML score {p_win:.2f} below {self.ml['threshold']:.2f}")
                return
        spread = meta["spread"]
        c = self.controls
        tp_dist = float(sig["tp"])
        if c.tp_pips:
            tp_dist = c.tp_pips * ctl.pip_size(job["symbol"], meta["point"])
            if tp_dist <= 2 * spread * meta["point"]:
                self.log("skip", f"{job['key']} {action}: {c.tp_pips:g}-pip target is not more than twice the "
                                 f"spread ({spread} pts)")
                return
        if spread * meta["point"] > p.get("spread_frac", 1.0) * sig["sl"]:
            self.log("skip", f"{job['key']} {action}: spread {spread} pts too wide for this setup")
            return
        if not s.trading_enabled or kill_switch_on():
            self.log("watch", f"{job['key']} would {action} (SL {sig['sl']:.5g}, TP {tp_dist:.5g}); "
                              f"not sent: {'kill switch on' if kill_switch_on() else 'trading off'}")
            return
        res = mt5_link.place_order(job["symbol"], action, c.lot, float(sig["sl"]), tp_dist, s,
                                   comment=self._tag(job), controls=c)
        if res["success"]:
            self.log("order", f"{job['key']} {action} {res['lots']} @ {res['price']} SL {res['sl']} TP {res['tp']}",
                     ticket=res["ticket"])
            note = f"ML score {p_win:.2f} (experiment)" if self.ml_state == "experiment" and p_win is not None else ""
            self.tg.send(tg.opened(job["key"], action, res["lots"], res["price"], res["sl"], res["tp"], note))
        else:
            self.log("refused", f"{job['key']} {action}: {res['reason']}")
            if res["reason"].startswith("Daily loss stop"):
                self.kill(res["reason"])
            elif _now() - self.last_refusal.get(res["reason"], _now() - timedelta(hours=1)) >= timedelta(minutes=30):
                self.last_refusal[res["reason"]] = _now()
                self.tg.send(tg.plain("🚫", f"Order refused, {job['key']} {action}: {res['reason']}"))
