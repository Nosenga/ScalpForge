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
   With "Entry orders" set to limit or stop on the dashboard, it places a pending
   order instead (buy/sell limit or stop, with SL, TP and an expiry).
5. Open ScalpForge trades older than the backtest's max hold are closed, as in
   the backtest.
6. If today's loss reaches MAX_DAILY_LOSS_PERCENT, the kill switch is turned on
   and every ScalpForge position is closed.
7. Trades opened and closed (with R), refusals, the kill switch and start/stop
   are sent to Telegram when TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are set.
"""

import ast
import csv
import json
import os
import threading
from collections import deque
from datetime import datetime, timedelta, timezone

from . import controls as ctl
from . import costs as costs_mod
from . import ml_filter, mt5_link
from . import notifier as tg
from . import strategy_select as ss
from strategies.ai_desk import AIDeskRunner
from .config import REPORTS_DIR, STATE_DIR, Settings, kill_switch_on, set_kill_switch
from .research import DEFAULT, MAX_HOLD
from .strategies import EXTRA_STRATEGIES, LIVE_ONLY, STRATEGIES, atr, signals, touch_levels, touch_signal

TF_MINUTES = {"M1": 1, "M5": 5, "M15": 15}     # M15: watch-only jobs


def _now():
    return datetime.now(timezone.utc)


def backtest_params() -> dict:
    """{"strategy:SYMBOL:TF": {"params":..., "candidate": bool, "test_avg_r":...}} from the last research run."""
    out = {}
    # backtest_indices.csv: indices, index futures and commodities (2026-12-18), watch-only
    for name in ("backtest_indices.csv", "backtest.csv"):
        path = os.path.join(REPORTS_DIR, name)
        if not os.path.exists(path):
            continue
        with open(path, encoding="utf-8") as f:
            for r in csv.DictReader(f):
                try:
                    params = json.loads(r["params"])
                except ValueError:
                    try:
                        params = ast.literal_eval(r["params"])      # written as a Python dict
                    except (ValueError, SyntaxError):
                        continue
                out[f"{r['strategy']}:{r['symbol'].upper()}:{r['tf']}"] = {
                    "params": params,
                    "candidate": r["candidate"] == "True", "test_avg_r": float(r["test_avg_r"]),
                    "test_trades": int(r["test_trades"]), "test_win_pct": float(r.get("test_win_pct") or 0)}
    return out


CANDLES = 700       # enough for EMA200 and for ny_sweep's previous New York day on M5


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
        self.pendings = {}                # ticket -> our waiting limit/stop order (see _pending_check)
        self.touch_fired = {}             # touch job -> forming candle it already acted on
        self.controls = ctl.load(self.settings)   # dashboard trade settings (inside .env hard limits)
        self.tg = tg.Notifier(self.settings.telegram_token, self.settings.telegram_chat_id, self.log)
        from .ai import AIRunner
        self.ai = AIRunner(self)                # news sit-out, AI pre-trade check (advisory), daily journal
        from .gold_evening import GoldEvening
        self.gold_evening = GoldEvening(self)   # paper only, can't send orders
        self.ai_desk = AIDeskRunner(self)  # AI Desk: AI_DESK_MODE=off|paper|demo in .env (off by default)
        self._load_jobs()
        self._load_ml()

    # ------------------------------------------------------------ setup
    def _load_jobs(self):
        bt = backtest_params()
        keys, self.strategy_source = ss.load(self.settings)
        watch = [k for k in ss.load_watch() if k not in keys]
        jobs = []
        for key in keys + watch:
            parts = key.split(":")
            if len(parts) != 3 or parts[0] not in {**STRATEGIES, **LIVE_ONLY, **EXTRA_STRATEGIES} or parts[2].upper() not in TF_MINUTES:
                self.log("error", f"Ignored bad STRATEGIES entry '{key}' (use strategy:SYMBOL:M1|M5)")
                continue
            name, sym, tf = parts[0], parts[1].upper(), parts[2].upper()
            k = f"{name}:{sym}:{tf}"
            info = bt.get(k, {})
            if name in LIVE_ONLY:        # borrows the tested settings of its candle-close twin
                twin = bt.get(f"{LIVE_ONLY[name]}:{sym}:{tf}", {})
                info = {"params": twin.get("params", dict(DEFAULT)), "candidate": False}
            jobs.append({"key": k, "strategy": name, "symbol": sym, "tf": tf,
                              "params": info.get("params", dict(DEFAULT)),
                              "candidate": info.get("candidate", False),
                              "test_avg_r": info.get("test_avg_r"), "test_trades": info.get("test_trades"),
                              "test_win_pct": info.get("test_win_pct"), "watch": key in watch})
            if key in watch:
                continue                 # one summary line below instead of a warning per job
            if not info.get("candidate"):
                self.log("warn", f"{k} did NOT pass the held-out backtest; on a demo account this is a forward test only")
        if watch:
            self.log("info", f"{len(watch)} watch-only job(s): signals are paper-traded and logged, no orders sent")
        self.jobs = jobs                 # swapped in one step; the loop keeps iterating its old list safely

    def set_strategies(self, keys):
        """Apply and save the strategy list picked on the dashboard (already validated)."""
        old = {j["key"] for j in self.jobs if not j.get("watch")}
        ss.save(keys)
        self._load_jobs()
        new = {j["key"] for j in self.jobs if not j.get("watch")}
        added, removed = sorted(new - old), sorted(old - new)
        msg = ("Strategies changed: " + (f"on {', '.join(added)}" if added else "")
               + ("; " if added and removed else "") + (f"off {', '.join(removed)}" if removed else "")
               if added or removed else "Strategies saved (no change)")
        self.log("info", msg + ". Open trades keep their stop, target and time exit.")
        self.tg.send(tg.plain("🧩", f"{msg}\nRunning: {', '.join(sorted(new)) or 'none'}"), kind="activity")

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
               f"{c.max_trades_day} trades/day, take profit {tp}"
               + (f", entry {c.entry_type} orders {c.entry_atr:g} ATR away, {c.entry_expiry} candles"
                  if c.entry_type != "market" else ", entry at market")
               + (", SPREAD CHECKS OFF" if c.ignore_spread else ""))
        self.log("info", msg)
        self.tg.send(tg.plain("⚙️", msg), kind="activity")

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
        self.ai.start()
        mode = "ON (demo only)" if self.settings.trading_enabled else "OFF (watch only)"
        self.log("info", f"Bot started with {len(self.jobs)} strategy job(s); trading {mode}")
        jobs = ", ".join(j["key"] for j in self.jobs) or "none"
        ml = {"on": "on", "experiment": "EXPERIMENT (failed held-out test)",
              "refused": "refused (did not pass)"}.get(self.ml_state, "off")
        self.tg.send(f"▶️ <b>Started</b>\nJobs: <code>{tg.escape(jobs)}</code>\nTrading: {mode}\nML filter: {ml}"
                     + ("\n🛑 Kill switch is ON" if kill_switch_on() else ""), kind="activity")

    def stop(self, reason: str = "paused on the dashboard"):
        self._stop.set()
        self.running = False
        self.log("info", f"Bot stopped ({reason})")
        self._cancel_pendings("bot stopped")     # nobody would watch their time exit once filled
        self.tg.send(tg.plain("⏸", f"Stopped: {reason}"), kind="activity")

    def kill(self, reason: str = "Kill switch pressed"):
        set_kill_switch(True, reason)
        try:
            res = mt5_link.close_all(self.settings)
            msg = (f"{reason}: closed {len(res['closed'])} position(s)"
                   + (f", cancelled {len(res['cancelled'])} waiting order(s)" if res.get("cancelled") else "")
                   + (f", failed {res['errors']}" if res["errors"] else ""))
            self.log("kill", msg)
        except Exception as e:  # noqa: BLE001
            msg = f"{reason}, but closing positions failed: {e}"
            self.log("error", msg)
        self.tg.send(tg.plain("🛑", f"KILL SWITCH ON. {msg}. No new orders until you reset it on the dashboard."), kind="warning")

    # ------------------------------------------------------------ loop
    def _loop(self):
        from . import keep_awake
        if keep_awake.hold():
            self.log("info", "Keeping the PC awake while the bot runs (closing the lid or the power button still sleeps it)")
        try:
            self._loop_body()
        finally:
            keep_awake.release()

    def _loop_body(self):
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
        self._equity = float(acc.get("equity") or 0)
        # daily loss stop
        start_bal = mt5_link.day_start_balance(acc, s)
        if start_bal > 0 and not kill_switch_on():
            loss = (start_bal - acc["equity"]) / start_bal * 100
            if loss >= s.max_daily_loss_pct:
                self.kill(f"Daily loss stop ({loss:.2f}% >= {s.max_daily_loss_pct}%)")
        self._watch_closes(acc)
        self._pending_check()
        self._time_exits()
        try:
            self.gold_evening.step()
            self.gold_evening.error = ""
        except Exception as e:  # noqa: BLE001
            self.gold_evening.error = str(e)
        self._rates_cache = {}           # many jobs share a symbol: fetch each symbol/timeframe once per pass
        self._paper_check()
        for job in self.jobs:
            try:
                self._run_job(job)
            except Exception as e:  # noqa: BLE001
                if not job.get("watch"):
                    raise
                msg = f"{job['key']} (watch-only): {e}"   # a bad watch symbol must not stop real jobs
                if self.last_eval.get(job["key"], {}).get("result") != msg:
                    self.log("error", msg)
                self.last_eval[job["key"]] = {"candle": "-", "result": msg}
        if self.ai_desk.enabled:
            try:
                self.ai_desk.tick()      # once per closed M5 candle; logs to state/ai_desk_log.jsonl
            except Exception as e:  # noqa: BLE001  (the desk must never stop the other jobs)
                msg = f"AI Desk: {e}"
                if self.last_eval.get("ai_desk", {}).get("result") != msg:
                    self.log("error", msg)
                self.last_eval["ai_desk"] = {"candle": "-", "result": msg}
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
                job = self._job_for_comment(p.get("comment", ""))
                self.log("exit", f"Closed {p['action']} {p['our_symbol']} #{ticket} ({info['reason']}): "
                                 f"{r:+.2f}R, {info['profit']:+.2f} {acc['currency']}", profit=info["profit"], r=r,
                         job=job, ticket=ticket)
                self.tg.send(tg.closed(p["our_symbol"], p["action"], p["entry"], info["price"], r,
                                       info["profit"], acc["currency"], info["reason"]), kind="result")
        self.open_pos = now

    # ------------------------------------------------------------ limit / stop orders
    def _cancel_pendings(self, why, keep=lambda o: False):
        """Cancel ScalpForge's waiting orders (except the ones keep() likes) and say so in the log."""
        if not getattr(self.settings, "trading_enabled", True) and not kill_switch_on():
            return               # a watch-only copy must not cancel the orders of the ScalpForge that trades
        try:
            for o in mt5_link.pending_orders(self.settings):
                if keep(o):
                    continue
                ok = mt5_link.cancel_order(o["ticket"])
                if ok:
                    self.pendings.pop(o["ticket"], None)
                self.log("info" if ok else "error", f"{o['action']} {o['kind']} {o['our_symbol']} @ {o['entry']} "
                                                    f"{'cancelled' if ok else 'could NOT be cancelled'} ({why})")
        except Exception as e:  # noqa: BLE001
            self.log("error", f"Cancelling waiting orders failed: {e}")

    def _pending_check(self):
        """Notice waiting orders that filled, expired or are no longer wanted."""
        waiting = {o["ticket"]: o for o in mt5_link.pending_orders(self.settings)}
        for t, o in list(self.pendings.items()):
            if t in waiting:
                continue
            p = (self.open_pos or {}).get(t)
            if p is None and mt5_link.closed_info(t):      # filled AND closed between two checks
                p = dict(o)
                self.open_pos = {**(self.open_pos or {}), t: p}      # _watch_closes reports the close next pass
            elif p is None and o.get("missing", 0) < 2:    # MT5's order/position/history lists can lag a moment
                o["missing"] = o.get("missing", 0) + 1
                continue
            del self.pendings[t]
            if p is None:
                self.log("info", f"{o['job']} {o['action']} {o['kind']} @ {o['entry']} was not filled: expired or cancelled")
                continue
            sign = 1 if o["action"] == "BUY" else -1
            slip = round((p["entry"] - o["entry"]) * sign, o["digits"])
            self.log("order", f"{o['job']} {o['action']} {o['kind']} FILLED {o['lots']} @ {p['entry']} SL {p['sl']} TP {p['tp']}"
                              + (f" (slippage {slip:+g})" if slip else ""), ticket=t, job=o["job"], slip=slip, cost_r=o.get("cost_r"))
            self.tg.send(tg.opened(o["job"], o["action"], o["lots"], p["entry"], p["sl"], p["tp"], f"{o['kind']} order filled"), kind="activity")
        if not waiting:
            return
        if kill_switch_on():
            return self._cancel_pendings("kill switch on")
        now, keys = _now(), {j["key"] for j in self.jobs if not j.get("watch")}
        for t, o in waiting.items():
            mine = self.pendings.get(t)
            why = ("left over from before a restart" if mine is None else
                   "strategy switched off" if mine["job"] not in keys else
                   "entry orders changed on the dashboard" if mine["kind"] != self.controls.entry_type else
                   "expired" if now >= mine["until"] else None)
            if why:
                self._cancel_pendings(why, keep=lambda x, t=t: x["ticket"] != t)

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
                    self.tg.send(tg.plain("⚠️", f"Time exit FAILED for {p['our_symbol']} #{p['ticket']}"), kind="warning")

    @staticmethod
    def _tf_from_comment(comment: str):
        """'SF RSI2 M5 ...' -> 'M5'. Works even after the strategy was switched off on the dashboard."""
        parts = comment.split()
        if len(parts) >= 3 and parts[0] == "SF" and parts[2] in TF_MINUTES:
            return parts[2]
        return None

    SHORT = {"ema_pullback": "EMAPB", "bb_revert": "BBREV", "donchian_break": "DONCH",
             "rsi2_trend": "RSI2", "london_orb": "ORB", "donchian_touch": "DTOUCH", "ma_cross": "MACROSS",
             "ny_sweep": "NYSWEEP", "asia_range": "ASIA", "smc_zone": "SMC", "band_snap": "BANDSNAP", "ai_desk": "AIDESK"}

    @classmethod
    def _tag(cls, job):
        return f"SF {cls.SHORT[job['strategy']]} {job['tf']}"

    def _job_for_comment(self, comment: str):
        """'SF DTOUCH M5' -> 'donchian_touch:XAUUSD:M5' while that job runs, else the comment itself."""
        job = next((j for j in self.jobs if comment.startswith(self._tag(j))), None)
        return job["key"] if job else comment

    def _rates(self, job):
        cache = getattr(self, "_rates_cache", None)
        key = (job["symbol"], job["tf"])
        if cache is None:
            return mt5_link.rates(job["symbol"], job["tf"], CANDLES, self.settings)
        if key not in cache:
            cache[key] = mt5_link.rates(job["symbol"], job["tf"], CANDLES, self.settings)
        return cache[key]

    # ------------------------------------------------------------ watch-only paper trades
    def _paper_open(self, job, action, sl_dist, tp_dist, meta, costs=None):
        """Record a pretend trade at the live price; nothing is sent to MT5."""
        paper = self.__dict__.setdefault("paper", {})
        if job["key"] in paper:
            return                       # one paper trade per job at a time, like the real bot
        q = mt5_link.tick(job["symbol"], self.settings)
        side = 1 if action == "BUY" else -1
        entry = q["ask"] if side == 1 else q["bid"]
        d = meta["digits"]
        exit_at = None
        if job.get("strategy") == "asia_range":          # tested with a 16:00 New York time exit
            from zoneinfo import ZoneInfo
            from .strategies import ASIA_EXIT_NY_MIN
            ny = _now().astimezone(ZoneInfo("America/New_York"))
            cut = ny.replace(hour=ASIA_EXIT_NY_MIN // 60, minute=ASIA_EXIT_NY_MIN % 60, second=0, microsecond=0)
            exit_at = (cut if cut > ny else cut + timedelta(days=1)).astimezone(timezone.utc)
        paper[job["key"]] = {"exit_at": exit_at, "side": side, "entry": entry, "sl": entry - side * sl_dist,
                             "tp": entry + side * tp_dist, "risk": sl_dist, "opened": _now(),
                             "symbol": job["symbol"], "tf": job["tf"], "costs": costs}
        self.log("paper", f"{job['key']} paper {action} @ {entry:.{d}f} SL {entry - side * sl_dist:.{d}f} "
                          f"TP {entry + side * tp_dist:.{d}f} (watch-only, no order)", job=job["key"])

    def _paper_check(self):
        """Close paper trades on stop, target (checked each poll on the live bid/ask) or the time exit."""
        paper = self.__dict__.get("paper") or {}
        for key, t in list(paper.items()):
            try:
                q = mt5_link.tick(t["symbol"], self.settings)
            except Exception:  # noqa: BLE001
                continue
            px = q["bid"] if t["side"] == 1 else q["ask"]          # the side you would close on
            moved = (px - t["entry"]) * t["side"]
            held = (_now() - t["opened"]).total_seconds() / 60
            why = ("stop loss" if moved <= -t["risk"] else
                   "take profit" if px * t["side"] >= t["tp"] * t["side"] else
                   "time exit" if (_now() >= t["exit_at"] if t.get("exit_at") else
                                   held >= MAX_HOLD[t["tf"]] * TF_MINUTES[t["tf"]]) else None)
            if why is None:
                continue
            # a real stop/target order fills at its level, so don't count the overshoot between polls
            r = (-1.0 if why == "stop loss" else
                 (t["tp"] - t["entry"]) * t["side"] / t["risk"] if why == "take profit" else moved / t["risk"])
            del paper[key]
            c = t.get("costs")
            if c:   # fills were at bid/ask (spread paid); take off the slippage a real order would pay too
                r, gross = r - c["slip_r"], r + c["spread_r"]
                self.log("paper_exit", f"{key} paper trade closed ({why}): {r:+.2f}R after costs, {gross:+.2f}R before",
                         job=key, r=r, r_gross=gross, cost_r=c["spread_r"] + c["slip_r"],
                         **({"ai": t["ai"]} if t.get("ai") else {}))
            else:
                self.log("paper_exit", f"{key} paper trade closed ({why}): {r:+.2f}R", job=key, r=r)

    def live_stats(self) -> dict:
        """Per job, from the activity log: closed trades, wins, avg R and avg entry slippage."""
        path = os.path.join(STATE_DIR, "events.jsonl")
        if not os.path.exists(path):
            return {}
        stamp = os.path.getmtime(path)
        if getattr(self, "_stats_cache", (None,))[0] == stamp:
            return self._stats_cache[1]
        out, order_cost = {}, {}
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                job = e.get("job")
                if not job:
                    continue
                st = out.setdefault(job, {"orders": 0, "closed": 0, "wins": 0, "sum_r": 0.0, "profit": 0.0, "slips": [],
                                          "wins_r": [], "losses_r": [], "costed": 0, "sum_gross": 0.0, "sum_cost": 0.0})
                if e.get("kind") in ("order", "paper"):
                    st["orders"] += 1
                    if e.get("slip") is not None:
                        st["slips"].append(float(e["slip"]))
                    if e.get("kind") == "order" and e.get("cost_r") is not None and e.get("ticket"):
                        order_cost[e["ticket"]] = float(e["cost_r"])
                elif e.get("kind") in ("exit", "paper_exit") and e.get("r") is not None:
                    r = float(e["r"])
                    st["closed"] += 1
                    st["wins"] += r > 0
                    st["sum_r"] += r
                    st["profit"] += float(e.get("profit") or 0)
                    (st["wins_r"] if r > 0 else st["losses_r"]).append(r)
                    if e.get("ai") in ("take", "skip"):   # pooled: does the AI's opinion pick winners?
                        pool = out.setdefault(f"AI said {e['ai']} (all jobs)", {"orders": 0, "closed": 0, "wins": 0, "sum_r": 0.0,
                                              "profit": 0.0, "slips": [], "wins_r": [], "losses_r": [], "costed": 0,
                                              "sum_gross": 0.0, "sum_cost": 0.0})
                        pool["closed"] += 1
                        pool["wins"] += r > 0
                        pool["sum_r"] += r
                        (pool["wins_r"] if r > 0 else pool["losses_r"]).append(r)
                    cr = e.get("cost_r", order_cost.get(e.get("ticket")))    # old trades: no cost stored
                    if cr is not None:
                        st["costed"] += 1
                        st["sum_cost"] += float(cr)
                        st["sum_gross"] += float(e["r_gross"]) if e.get("r_gross") is not None else r + float(cr)
        for st in out.values():
            st["avg_r"] = round(st["sum_r"] / st["closed"], 3) if st["closed"] else None
            st["win_pct"] = round(100 * st["wins"] / st["closed"], 1) if st["closed"] else None
            st["avg_slip"] = round(sum(st["slips"]) / len(st["slips"]), 5) if st["slips"] else None
            w, l = st.pop("wins_r"), st.pop("losses_r")
            st["avg_win"] = round(sum(w) / len(w), 3) if w else None
            st["avg_loss"] = round(-sum(l) / len(l), 3) if l else None
            # the win rate this win/loss pair needs to break even
            st["need_win_pct"] = (round(100 * st["avg_loss"] / (st["avg_win"] + st["avg_loss"]), 1)
                                  if st["avg_win"] and st["avg_loss"] else None)
            n = st.pop("costed")
            st["costed_trades"] = n
            st["avg_r_gross"] = round(st.pop("sum_gross") / n, 3) if n else None
            st["cost_pct_stop"] = round(100 * st.pop("sum_cost") / n, 1) if n else None
            st["verdict"] = None if st["closed"] < 50 else ("making money after costs" if st["avg_r"] > 0 else "losing after costs")
            st["sum_r"] = round(st["sum_r"], 2)
            st["profit"] = round(st["profit"], 2)
            del st["slips"]
        self._stats_cache = (stamp, out)
        return out

    def _run_job(self, job):
        if job["strategy"] in LIVE_ONLY:
            return self._run_touch(job)
        s = self.settings
        df = self._rates(job).iloc[:-1]   # drop the forming candle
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
            return self._relaxed(job, action, float(sig["sl"]), float(sig["tp"]),
                                 mt5_link.symbol_meta(job["symbol"], s), "trading hours")
        meta = mt5_link.symbol_meta(job["symbol"], s)
        p_win = None
        if self.ml is not None and not job.get("watch"):    # model was never trained on watch symbols
            p_win = ml_filter.score(self.ml, df.reset_index(drop=True), meta["point"], job["symbol"],
                                    job["strategy"], int(sig["signal"]), float(sig["sl"]))
            if p_win < self.ml["threshold"]:
                self.log("skip", f"{job['key']} {action}: ML score {p_win:.2f} below {self.ml['threshold']:.2f}")
                return self._relaxed(job, action, float(sig["sl"]), float(sig["tp"]), meta, "ML filter")
        self._enter(job, action, float(sig["sl"]), float(sig["tp"]), meta, p_win, {}, atr_now=float(atr(df).iloc[-1]))

    def _run_touch(self, job):
        """Enter-on-touch breakout: checked every poll while the candle forms, at most once per candle."""
        s, p = self.settings, job["params"]
        df = self._rates(job)
        if len(df) < 251:
            return
        forming = df["time"].iloc[-1]
        done = df.iloc[:-1].reset_index(drop=True)
        candle = f"{forming:%Y-%m-%d %H:%M} UTC (forming)"
        if job["key"] not in self.last_bar:
            self.last_bar[job["key"]] = forming
            self.touch_fired[job["key"]] = forming     # never act on the candle the bot started in
            self.last_eval[job["key"]] = {"candle": candle, "result": "starts watching from the next candle"}
            return
        self.last_bar[job["key"]] = forming
        if self.touch_fired.get(job["key"]) == forming:
            return
        if self.controls.entry_type == "stop" and not job.get("watch"):
            return self._rest_at_level(job, forming, done, candle)
        lv = touch_levels(done)
        q = mt5_link.tick(job["symbol"], s)
        side = touch_signal(lv, q["bid"])
        meta = mt5_link.symbol_meta(job["symbol"], s)
        d = meta["digits"]
        watch = (f"waiting: buy above {lv['up']:.{d}f}" if lv["armed_up"] else "") + \
                (" / " if lv["armed_up"] and lv["armed_dn"] else "") + \
                (f"sell below {lv['dn']:.{d}f}" if lv["armed_dn"] else "")
        if side == 0:
            self.last_eval[job["key"]] = {"candle": candle, "result": watch or "not armed (ATR low or against EMA50)"}
            return
        self.touch_fired[job["key"]] = forming          # one decision per candle, taken or not
        action = "BUY" if side > 0 else "SELL"
        level = lv["up"] if side > 0 else lv["dn"]
        late = round((q["bid"] - level) * side, d)      # how far past the level the price already was
        self.last_eval[job["key"]] = {"candle": candle, "result": f"{action} on break of {level:.{d}f}"}
        sl = p["sl_atr"] * lv["atr"]
        self._enter(job, action, sl, p["rr"] * sl, meta, None,
                    {"level": level, "late": late}, note=f"break of {level:.{d}f}, {late:+.{d}f} past it")

    def _rest_at_level(self, job, forming, done, candle):
        """donchian_touch with stop orders: once per candle, leave a buy/sell stop AT the 20-candle high/low.
        Only the nearer armed side is placed (one order per symbol per strategy); it lasts for that candle."""
        self.touch_fired[job["key"]] = forming
        for t, o in list(self.pendings.items()):           # last candle's order, if the broker has not expired it yet
            if o["job"] == job["key"]:
                self._cancel_pendings("new candle, new level", keep=lambda x, t=t: x["ticket"] != t)
        lv, p = touch_levels(done), job["params"]
        bid = mt5_link.tick(job["symbol"], self.settings)["bid"]
        sides = [(lv["up"] - bid, "BUY", lv["up"])] * lv["armed_up"] + [(bid - lv["dn"], "SELL", lv["dn"])] * lv["armed_dn"]
        sides = sorted(x for x in sides if x[0] > 0)
        if not sides:
            self.last_eval[job["key"]] = {"candle": candle, "result": "no stop order (not armed, or already past the level)"}
            return
        _, action, level = sides[0]
        meta = mt5_link.symbol_meta(job["symbol"], self.settings)
        self.last_eval[job["key"]] = {"candle": candle, "result": f"{action} stop at {level:.{meta['digits']}f}"}
        sl = p["sl_atr"] * lv["atr"]
        self._enter(job, action, sl, p["rr"] * sl, meta, None, {}, level=level)

    def _cost(self, symbol, spread_price):
        """(round-trip cost in price, note): spread + slippage on the way in and out (reports/cost_model.json)."""
        if getattr(self, "_cost_model", None) is None:
            try:
                self._cost_model = costs_mod.load()
            except (OSError, ValueError):
                self._cost_model = {}
        slip = (self._cost_model.get(symbol) or {}).get("slip")
        if slip is None:
            return spread_price, "spread only, no measured slippage for this symbol"
        return spread_price + 2 * float(slip), ""

    def _ask_ai(self, job, action):
        """Advisory AI pre-trade check on the paper trade just opened (answer arrives later, in the AI thread)."""
        t = (self.__dict__.get("paper") or {}).get(job["key"])
        if t is None or not getattr(self, "ai", None) or "ai_asked" in t:
            return
        t["ai_asked"] = True
        try:
            df = self._rates(job).iloc[-13:-1]
            candles = [{"time": f"{r.time:%m-%d %H:%M}", "open": r.open, "high": r.high, "low": r.low, "close": r.close}
                       for r in df.itertuples()]
        except Exception:  # noqa: BLE001
            return
        self.ai.ask(t, job["key"], ss.ABOUT.get(job.get("strategy"), ("", ""))[1], action, candles, job["symbol"])

    def _relaxed(self, job, action, sl_dist, tp_dist, meta, rule):
        """Relaxed mode: a signal the strict entry filters skipped becomes a PAPER trade under "<job> relaxed",
        scored after costs, so we can see whether the filters skip winners or losers. Never a real order."""
        if getattr(self.controls, "filter_mode", "strict") != "relaxed" or not sl_dist or sl_dist <= 0:
            return
        cost, _ = self._cost(job["symbol"], meta["spread"] * meta["point"])
        spread = meta["spread"] * meta["point"]
        self._paper_open({**job, "key": f"{job['key']} relaxed", "watch": True}, action, float(sl_dist), float(tp_dist),
                         meta, costs={"spread_r": spread / sl_dist, "slip_r": (cost - spread) / sl_dist, "rule": rule})

    def _enter(self, job, action, sl_dist, tp_default, meta, p_win, extra, note="", atr_now=None, level=None):
        """Shared order path: cost rule, pip-target override, spread check, trading switch, risk guard, logging."""
        s, p = self.settings, job["params"]
        sig = {"sl": sl_dist, "tp": tp_default}
        spread = meta["spread"]
        c = self.controls
        tp_dist = float(sig["tp"])
        cost, cost_note = self._cost(job["symbol"], spread * meta["point"])
        cost_r = cost / sig["sl"] if sig["sl"] > 0 else None
        frac = float(getattr(s, "max_cost_sl_frac", 0) or 0)
        if frac and cost_r is not None and cost_r > frac:
            # applies to demo orders and paper jobs alike, even with "Ignore the spread" on (MAX_COST_SL_FRACTION=0 turns it off)
            self.log("skip", f"{job['key']} {action}: costs are {cost_r:.0%} of the stop, over the {frac:.0%} limit"
                             + (f" ({cost_note})" if cost_note else ""))
            return self._relaxed(job, action, sl_dist, tp_default, meta, "cost limit")
        news = self.ai.news.blocked(job["symbol"]) if getattr(self, "ai", None) else None
        if news:
            self.log("skip", f"{job['key']} {action}: sitting out high-impact news ({news})")
            return self._relaxed(job, action, sl_dist, tp_default, meta, "news")
        extra = {**extra, "cost_r": round(cost_r, 4)} if cost_r is not None else extra
        if job.get("watch"):
            # Paper trades test the strategy as it was backtested: its own target and spread rule. The pip
            # target and "ignore the spread" are for real orders only (a 50-pip target is 0.5 index points,
            # which turned every index paper trade into a +0.01R win and made the results meaningless).
            if spread * meta["point"] > p.get("spread_frac", 1.0) * sig["sl"]:
                self.log("skip", f"{job['key']} {action}: spread {spread} pts too wide for this setup")
                return self._relaxed(job, action, sl_dist, tp_default, meta, "spread")
            slip = cost - spread * meta["point"]
            self._paper_open(job, action, float(sig["sl"]), tp_dist, meta,
                             costs={"spread_r": spread * meta["point"] / sig["sl"], "slip_r": slip / sig["sl"]})
            return self._ask_ai(job, action)
        if c.tp_pips:
            tp_dist = c.tp_pips * ctl.pip_size(job["symbol"], meta["point"])
            if tp_dist <= 2 * spread * meta["point"] and not c.ignore_spread:
                self.log("skip", f"{job['key']} {action}: {c.tp_pips:g}-pip target is not more than twice the "
                                 f"spread ({spread} pts)")
                return self._relaxed(job, action, sl_dist, tp_default, meta, "pip target vs spread")
        if spread * meta["point"] > p.get("spread_frac", 1.0) * sig["sl"] and not c.ignore_spread:
            self.log("skip", f"{job['key']} {action}: spread {spread} pts too wide for this setup")
            return self._relaxed(job, action, sl_dist, tp_default, meta, "spread")
        if not s.trading_enabled or kill_switch_on():
            self.log("watch", f"{job['key']} would {action} (SL {sig['sl']:.5g}, TP {tp_dist:.5g}); "
                              f"not sent: {'kill switch on' if kill_switch_on() else 'trading off'}")
            return
        lot = c.lot
        if c.risk_pct:
            lot, money = ctl.risk_lot(getattr(self, "_equity", 0.0), c.risk_pct, float(sig["sl"]), meta, c.lot_cap)
            if lot is None:
                self.log("skip", f"{job['key']} {action}: the minimum lot would risk {money:.2f} at this stop, "
                                 f"more than {c.risk_pct:g}% of equity")
                return
        pending = c.entry_type != "market" and (level is not None or atr_now)
        if pending:
            candles = 1 if level is not None else c.entry_expiry
            minutes = candles * TF_MINUTES[job["tf"]]
            res = mt5_link.place_pending(job["symbol"], action, c.entry_type, lot, float(sig["sl"]), tp_dist, minutes, s,
                                         comment=self._tag(job), controls=c, level=level,
                                         distance=None if level is not None else c.entry_atr * atr_now)
        else:
            res = mt5_link.place_order(job["symbol"], action, lot, float(sig["sl"]), tp_dist, s,
                                       comment=self._tag(job), controls=c)
        if res["success"] and pending:
            self.pendings[res["ticket"]] = {
                "job": job["key"], "action": action, "kind": res["kind"], "entry": res["price"], "sl": res["sl"],
                "tp": res["tp"], "lots": res["lots"], "digits": meta["digits"], "our_symbol": job["symbol"],
                "comment": self._tag(job), "until": _now() + timedelta(minutes=minutes), "cost_r": extra.get("cost_r")}
            self.log("pending", f"{job['key']} {action} {res['kind']} {res['lots']} waiting @ {res['price']} SL {res['sl']} "
                                f"TP {res['tp']}, expires in {minutes:g} min")
        elif res["success"]:
            sign = 1 if action == "BUY" else -1
            slip = round((res["price"] - res["quote"]) * sign, meta["digits"]) if res.get("quote") else None
            self.log("order", f"{job['key']} {action} {res['lots']} @ {res['price']} SL {res['sl']} TP {res['tp']}"
                              + (f" (slippage {slip:+g})" if slip else "") + (f"; {note}" if note else ""),
                     ticket=res["ticket"], job=job["key"], slip=slip, **extra)
            if self.ml_state == "experiment" and p_win is not None:
                note = f"ML score {p_win:.2f} (experiment)"
            self.tg.send(tg.opened(job["key"], action, res["lots"], res["price"], res["sl"], res["tp"], note), kind="activity")
        else:
            if res["reason"].startswith("Daily losing-trade limit"):
                day = _now().date()
                if getattr(self, "_loss_limit_day", None) != day:      # say it once a day, not every signal
                    self._loss_limit_day = day
                    self.log("refused", f"{job['key']} {action}: {res['reason']}")
                    self.tg.send(tg.plain("🧯", f"Losing-trade limit reached ({s.max_losing_trades_day} a day). "
                                               "No new trades until 00:00 UTC (02:00 SA). Open trades keep their stop and target."), kind="warning")
                return
            self.log("refused", f"{job['key']} {action}: {res['reason']}")
            if res["reason"].startswith("Daily loss stop"):
                self.kill(res["reason"])
            elif _now() - self.last_refusal.get(res["reason"], _now() - timedelta(hours=1)) >= timedelta(minutes=30):
                self.last_refusal[res["reason"]] = _now()
                self.tg.send(tg.plain("🚫", f"Order refused, {job['key']} {action}: {res['reason']}"), kind="warning")
