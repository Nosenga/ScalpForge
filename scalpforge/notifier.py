"""
Telegram alerts through the same free bot as SignalForge. Every message starts
with "⚡ ScalpForge" so you can tell it apart from SignalForge's signals.

Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in ScalpForge's .env (copy them
from lazy-trader-hub/backend/.env). If either is blank, alerts are off.

Messages are sent from a background thread and never raise, so a slow or
failing Telegram can never hold up or break the trading loop. The token is
never logged or shown on the dashboard.
"""

import json
import queue
import threading
import time
import urllib.error
import urllib.request
from html import escape

API = "https://api.telegram.org"
TAG = "⚡ <b>ScalpForge</b>"
# ForgeHub layout, the same in every Forge (signalforge/backend/forgehub/layout.py)
KINDS = {"signal": "📈 <b>SIGNAL</b>", "activity": "⚙️ <b>ACTIVITY</b>", "result": "📊 <b>RESULT</b>",
         "warning": "⚠️ <b>WARNING</b>", "lab": "🧪 <b>LAB</b>"}


def header(kind: str = "activity", unproven: bool = False) -> str:
    return f"{TAG} │ {KINDS.get(kind, KINDS['activity'])}" + (" · ⚠️ <b>UNPROVEN</b>" if unproven else "")


class Notifier:
    def __init__(self, token: str, chat_id: str, log=None):
        self.token = (token or "").strip()
        self.chat_id = (chat_id or "").strip()
        self.log = log
        self.last_error = ""
        self._q = queue.Queue(maxsize=200)
        if self.enabled:
            threading.Thread(target=self._worker, name="scalpforge-telegram", daemon=True).start()

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    def send(self, html: str, kind: str = "activity", unproven: bool = False) -> None:
        """Queue a message (HTML) under the ForgeHub header (kind: signal, activity, result, warning, lab)."""
        if not self.enabled:
            return
        try:
            self._q.put_nowait(f"{header(kind, unproven)}\n{html}")
        except queue.Full:
            pass

    def flush(self, timeout: float = 5.0):
        """Wait (up to timeout) for queued messages to go out, e.g. before the app exits."""
        end = time.time() + timeout
        while self.enabled and self._q.unfinished_tasks and time.time() < end:
            time.sleep(0.1)

    def _worker(self):
        while True:
            text = self._q.get()
            try:
                self._post(text)
                self.last_error = ""
            except Exception as e:  # noqa: BLE001
                msg = str(e).replace(self.token, "***")
                if msg != self.last_error and self.log:
                    self.log("error", f"Telegram: {msg}", notify=False)
                self.last_error = msg
            finally:
                self._q.task_done()

    def _post(self, text: str):
        data = json.dumps({"chat_id": self.chat_id, "text": text, "parse_mode": "HTML",
                           "disable_web_page_preview": True}).encode("utf-8")
        req = urllib.request.Request(f"{API}/bot{self.token}/sendMessage", data=data,
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                r.read()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", errors="replace")[:200]
            try:
                body = json.loads(body).get("description", body)
            except ValueError:
                pass
            raise RuntimeError(f"HTTP {e.code}: {body}") from None
        except urllib.error.URLError as e:
            raise RuntimeError(f"network error: {e.reason}") from None


# ------------------------------------------------------------------ messages

def opened(job_key, action, lots, price, sl, tp, ml_note=""):
    icon = "🟢" if action == "BUY" else "🔴"
    return (f"{icon} <b>Opened {escape(action)} {escape(job_key.split(':')[1])}</b>\n"
            f"<code>Entry {price}</code>\n<code>SL    {sl}</code>\n<code>TP    {tp}</code>\n"
            f"{lots} lots · {escape(job_key)}" + (f"\n<i>{escape(ml_note)}</i>" if ml_note else ""))


def closed(symbol, action, entry, exit_price, r, profit, currency, reason):
    icon = "✅" if profit > 0 else "❌" if profit < 0 else "➖"
    return (f"{icon} <b>Closed {escape(action)} {escape(symbol)}</b> · {escape(reason)}\n"
            f"<code>{entry} → {exit_price}</code>\n"
            f"<b>{r:+.2f}R</b> · {profit:+.2f} {escape(currency)}")


def plain(icon, text):
    return f"{icon} {escape(text)}"
