"""
Local dashboard. Standard library only, bound to 127.0.0.1 (never the network).

    python -m scalpforge            # starts the dashboard and the bot

No login, because nothing outside this PC can reach it. Two guards stop
other websites open in your browser from pressing buttons for you:
- the Host header must be 127.0.0.1/localhost on our port (blocks DNS rebinding)
- every POST must carry the X-ScalpForge header, which a plain cross-site
  form cannot send.
"""

import csv
import json
import mimetypes
import os
import socket
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import controls as ctl
from . import strategy_select as ss
from . import mt5_link
from .bot import Bot
from .config import KILL_FILE, REPORTS_DIR, STATIC_DIR, kill_switch_on, set_kill_switch

BOT: Bot = None
PORT = 0
AVOID = {8000, 8001}


def free_port(start: int) -> int:
    p = start
    while p in AVOID or not _is_free(p):
        p += 1
    return p


def _is_free(p: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", p))
            return True
        except OSError:
            return False


def _status() -> dict:
    s = BOT.settings
    out = {
        "bot_running": BOT.running, "trading_enabled": s.trading_enabled, "kill_switch": kill_switch_on(),
        "kill_reason": open(KILL_FILE, encoding="utf-8").read() if kill_switch_on() else "",
        "limits": {"max_lot": s.max_lot, "lot": s.lot, "max_positions": s.max_positions,
                   "max_daily_loss_pct": s.max_daily_loss_pct, "max_losing_trades_day": s.max_losing_trades_day, "max_spread_sl_frac": s.max_spread_sl_frac,
                   "max_spread_points": s.max_spread_points, "allowed_symbols": s.allowed_symbols},
        "controls": ctl.asdict(BOT.controls), "hard_limits": ctl.hard_limits(s),
        "pip_sizes": {j["symbol"]: _pip(j["symbol"]) for j in BOT.jobs if not j.get("watch")},
        "ml_filter": BOT.ml_state,
        "last_check": BOT.last_check, "last_eval": BOT.last_eval, "gold_evening": BOT.gold_evening.status(),
        "telegram": BOT.tg.enabled, "telegram_error": BOT.tg.last_error,
        "jobs": BOT.jobs, "live_stats": BOT.live_stats(), "events": list(BOT.events)[:100], "last_error": BOT.last_error,
        "mt5": None, "account": None, "positions": [], "pending": [], "deals": [],
        "blues": BOT.blues.status(),
        "ai_desk": BOT.ai_desk.status(),
        "mt5_login": mt5_link.login_info(),     # account number and server only, never the password
    }
    try:
        acc = mt5_link.account()
        out["mt5"] = "connected"
        out["account"] = acc
        out["day_start_balance"] = mt5_link.day_start_balance(acc, s)
        out["positions"] = mt5_link.positions(s)
        out["pending"] = mt5_link.pending_orders(s)
        out["deals"] = mt5_link.today_deals(s)
        out["losses_today"] = sum(1 for d in out["deals"] if d["profit"] < 0)
    except Exception as e:  # noqa: BLE001
        out["mt5"] = f"error: {e}"
    return out


def _pip(symbol):
    try:
        return ctl.pip_size(symbol, mt5_link.symbol_meta(symbol, BOT.settings)["point"])
    except Exception:  # noqa: BLE001
        return None


def _backtest() -> dict:
    path = os.path.join(REPORTS_DIR, "backtest.csv")
    if not os.path.exists(path):
        return {"rows": []}
    with open(path, encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return {"rows": rows, "generated": os.path.getmtime(path)}


class Handler(BaseHTTPRequestHandler):
    server_version = "ScalpForge"

    def log_message(self, *a):          # keep the console quiet
        pass

    def _host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").lower()
        return host in {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

    def _send(self, code: int, body: bytes, ctype: str = "application/json"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code=200):
        self._send(code, json.dumps(obj, default=str).encode())

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, b"forbidden", "text/plain")
        path = self.path.split("?")[0]
        if path == "/api/status":
            return self._json(_status())
        if path == "/api/backtest":
            return self._json(_backtest())
        if path == "/api/strategies":
            return self._json({"source": BOT.strategy_source, "allowed_symbols": BOT.settings.allowed_symbols,
                               "enabled": [j["key"] for j in BOT.jobs if not j.get("watch")],      # watch-only jobs
                               "catalog": ss.catalog([j["key"] for j in BOT.jobs if not j.get("watch")], BOT.settings)})
        if path == "/":
            path = "/index.html"
        name = os.path.basename(path)          # flat static folder, no traversal
        file = os.path.join(STATIC_DIR, name)
        if os.path.isfile(file):
            with open(file, "rb") as f:
                return self._send(200, f.read(), mimetypes.guess_type(file)[0] or "application/octet-stream")
        self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if not self._host_ok() or self.headers.get("X-ScalpForge") != "1":
            return self._send(403, b"forbidden", "text/plain")
        path = self.path.split("?")[0]
        if path == "/api/kill":
            BOT.kill("Kill switch pressed on the dashboard")
        elif path == "/api/reset-kill":
            set_kill_switch(False)
            BOT.log("info", "Kill switch reset")
        elif path == "/api/controls":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 10_000:
                    raise ValueError("Request too large")
                data = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(data, dict):
                    raise ValueError("Expected an object")
                c = ctl.validate(data, BOT.settings)
            except (ValueError, json.JSONDecodeError) as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            BOT.set_controls(c)
            return self._json({"ok": True, "controls": ctl.asdict(c)})
        elif path == "/api/strategies":
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 10_000:
                    raise ValueError("Request too large")
                data = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(data, dict):
                    raise ValueError("Expected an object")
                keys = ss.validate(data.get("strategies"), BOT.settings)
            except (ValueError, json.JSONDecodeError) as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            BOT.set_strategies(keys)
            return self._json({"ok": True, "strategies": [j["key"] for j in BOT.jobs if not j.get("watch")]})
        elif path == "/api/blues":
            from . import blues
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 10_000:
                    raise ValueError("Request too large")
                data = json.loads(self.rfile.read(n) or b"{}")
                if not isinstance(data, dict):
                    raise ValueError("Expected an object")
                cfg = blues.validate(data, BOT.settings)
            except (ValueError, json.JSONDecodeError) as e:
                return self._json({"ok": False, "error": str(e)}, 400)
            BOT.blues.set(cfg)
            return self._json({"ok": True, "blues": BOT.blues.status()})
        elif path == "/api/blues/close":
            try:
                res = BOT.blues.close_basket()
            except Exception as e:  # noqa: BLE001
                return self._json({"ok": False, "error": str(e)}, 500)
            BOT.log("info", f"Blues Chaser basket closed from the dashboard: {len(res['closed'])} trade(s)"
                            + (f", FAILED {res['errors']}" if res["errors"] else ""))
            return self._json({"ok": True, **res})
        elif path == "/api/blues/paper/reset":
            BOT.blues.paper.reset()
            BOT.log("info", "Blues Chaser paper accounts reset to R500")
        elif path == "/api/telegram/test":
            if not BOT.tg.enabled:
                return self._json({"ok": False, "error": "Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env"}, 400)
            from . import notifier
            BOT.tg.send(notifier.plain("🔔", "Test alert from the ScalpForge dashboard"), kind="activity")
        elif path == "/api/bot/start":
            BOT.start()
        elif path == "/api/bot/stop":
            by_hub = "telegram" in (self.headers.get("X-Paused-By") or "").lower()
            BOT.stop("paused from Telegram (Forge Hub)" if by_hub else "paused on the dashboard")
        else:
            return self._send(404, b"not found", "text/plain")
        self._json({"ok": True})


def _watchdog():
    """Warn (log + Telegram) if the bot loop stops finishing passes while it should be running."""
    from datetime import datetime, timezone
    from . import notifier
    warned = False
    last = time.time()
    while True:
        time.sleep(30)
        gap, last = time.time() - last, time.time()
        if gap > 120:                 # this thread slept far longer than 30 s: the whole PC was asleep
            BOT.log("warn", f"The PC was asleep for about {gap / 60:.0f} min: ScalpForge was frozen and "
                            "missed any signals in that time (not an MT5 or bot fault)")
            BOT.last_check = None     # don't also report a stuck loop; the next pass sets it again
            continue
        if not BOT.running or BOT.last_check is None:
            continue
        stale = (datetime.now(timezone.utc) - BOT.last_check).total_seconds()
        if stale > 180 and not warned:
            BOT.log("error", f"Bot loop has not finished a check for {stale / 60:.0f} min (MT5 not answering?)")
            BOT.tg.send(notifier.plain("⚠️", f"Bot loop stuck for {stale / 60:.0f} min. Check MT5 and restart ScalpForge."), kind="warning")
            warned = True
        elif stale <= 180 and warned:
            BOT.log("info", "Bot loop is running again")
            warned = False


def main():
    global BOT, PORT
    BOT = Bot()
    PORT = free_port(BOT.settings.port)
    httpd = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = f"http://127.0.0.1:{PORT}"
    print(f"ScalpForge dashboard: {url}   (Ctrl+C to stop)")
    print(f"Trading: {'ON (DEMO only)' if BOT.settings.trading_enabled else 'OFF, watch only'}; "
          f"kill switch {'ON' if kill_switch_on() else 'off'}; jobs: {[j['key'] for j in BOT.jobs] or 'none'}")
    BOT.start()
    threading.Thread(target=_watchdog, name="scalpforge-watchdog", daemon=True).start()
    if os.getenv("SCALPFORGE_NO_BROWSER", "") == "":
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        BOT.blues.shutdown()
        BOT.stop("ScalpForge was shut down")
        BOT.tg.flush()
        httpd.server_close()
