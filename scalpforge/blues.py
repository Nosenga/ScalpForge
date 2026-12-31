"""
Blues Chaser on the dashboard (strategies/blues_chaser.py run inside ScalpForge).

- Settings live in state/blues.json and are changed on the dashboard. It is
  OFF by default.
- It runs in its own thread, about 4 checks a second, but only while the bot
  is running, TRADING_ENABLED=true and the kill switch is off.
- Every order still goes through mt5_link.place_order -> risk_guard (DEMO
  only, MAX_LOT, MAX_POSITIONS, one position per symbol per tag, daily limits,
  stop loss required, spread) with the dashboard trade settings, so the
  dashboard lot cap and "max trades per day" apply to it too.
- Switching it off closes its open trades (they are only managed while it runs).
- Target and stop are PRICE distances: on XAUUSD 0.5 = 50 cents of gold price.
"""

import json
import os
import threading
import time
from dataclasses import asdict, dataclass

from . import mt5_link
from .blues_paper import BluesPaper
from . import notifier as tg
from .config import STATE_DIR, Settings, kill_switch_on
from .controls import ABSOLUTE_MAX_LOT

PATH = os.path.join(STATE_DIR, "blues.json")
TAG = "BluesChaser"
LOOP_SECONDS = 0.25
ERROR_WAIT = 5.0
REFUSAL_REPEAT = 600        # log the same refusal reason again only after 10 minutes
_lock = threading.Lock()


@dataclass
class BluesSettings:
    enabled: bool = False
    symbol: str = "XAUUSD"
    volume: float = 0.01
    target: float = 0.5      # price distance to take profit
    stop: float = 5.0        # price distance to the stop loss (sent to MT5)
    basket: int = 5          # most trades open at once (risk guard limits still apply)


def validate(data: dict, s: Settings) -> BluesSettings:
    """Raise ValueError with a plain message if anything is out of range."""
    d = BluesSettings()
    try:
        enabled = data.get("enabled", d.enabled)
        if not isinstance(enabled, bool):
            raise ValueError("enabled must be true or false")
        symbol = str(data.get("symbol", d.symbol)).upper().strip()
        volume = float(data.get("volume", d.volume))
        target = float(data.get("target", d.target))
        stop = float(data.get("stop", d.stop))
        basket = data.get("basket", d.basket)
        if isinstance(basket, float) and basket.is_integer():
            basket = int(basket)
        if not isinstance(basket, int) or isinstance(basket, bool):
            raise ValueError("Basket size must be a whole number")
    except (TypeError, ValueError) as e:
        raise ValueError(str(e) if "must" in str(e) else "Every setting must be a number") from None
    for name, v in (("volume", volume), ("target", target), ("stop", stop)):
        if v != v:
            raise ValueError(f"{name} must be a number")
    if symbol not in s.allowed_symbols:
        raise ValueError(f"{symbol} is not in ALLOWED_SYMBOLS in .env")
    cap = min(s.max_lot, ABSOLUTE_MAX_LOT)
    if not 0.01 <= volume <= cap:
        raise ValueError(f"Volume must be between 0.01 and {cap} (MAX_LOT)")
    if not 0 < target <= 50:
        raise ValueError("Target must be above 0 and at most 50 (price distance)")
    if not 0 < stop <= 500:
        raise ValueError("Stop must be above 0 and at most 500 (price distance)")
    if stop <= target:
        raise ValueError("Stop must be further away than the target")
    if not 1 <= basket <= 10:
        raise ValueError("Basket size must be 1 to 10")
    return BluesSettings(enabled, symbol, round(volume, 2), target, stop, basket)


def load(s: Settings) -> BluesSettings:
    try:
        with open(PATH, encoding="utf-8") as f:
            return validate(json.load(f), s)
    except (OSError, ValueError, AttributeError):
        return BluesSettings()


def save(b: BluesSettings) -> None:
    os.makedirs(STATE_DIR, exist_ok=True)
    with _lock:
        tmp = PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(asdict(b), f, indent=2)
        os.replace(tmp, PATH)


class LinkConnector:
    """utils.mt5_connector's interface, on the running bot's settings and dashboard controls."""

    def __init__(self, bot):
        self.bot = bot

    def get_tick(self, symbol):
        return mt5_link.tick(symbol, self.bot.settings)

    def send_order(self, symbol, direction, volume, sl_distance, tp_distance=None, comment=TAG):
        return mt5_link.place_order(symbol, direction, float(volume), float(sl_distance), tp_distance,
                                    self.bot.settings, comment=comment, controls=self.bot.controls)

    def open_positions(self, symbol=None, tag=None):
        return [p for p in mt5_link.positions(self.bot.settings)
                if (not symbol or str(p.get("our_symbol", "")).upper() == symbol.upper())
                and (not tag or str(p.get("comment", "")).startswith(tag))]

    def close_position(self, ticket, comment="BluesChaser close"):
        for p in mt5_link.positions(self.bot.settings):
            if p["ticket"] == ticket:
                return bool(mt5_link.close_position(p, self.bot.settings, comment))
        return False


class BluesRunner:
    def __init__(self, bot):
        self.bot = bot
        self.cfg = load(bot.settings)
        self.engine = None
        self.paper = BluesPaper(bot)              # the modified version, on its own R500 paper accounts
        self.state = "off"
        self.last_error = ""
        self._step_lock = threading.Lock()
        self._refusals = {}
        self._thread = None
        self._stop = threading.Event()

    # ---------------------------------------------------------------- control
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="scalpforge-blues", daemon=True)
        self._thread.start()

    def shutdown(self):
        self._stop.set()

    def set(self, cfg: BluesSettings):
        """Apply and save settings from the dashboard (already validated)."""
        with self._step_lock:
            was_on = self.cfg.enabled
            save(cfg)
            self.cfg = cfg
            self.engine = None                    # rebuilt with the new settings (adopts open trades)
            if was_on and not cfg.enabled:
                res = self.close_basket()
                msg = f"Blues Chaser switched OFF; closed {len(res['closed'])} trade(s)" + (
                    f", FAILED {res['errors']}" if res["errors"] else "")
            elif cfg.enabled and not was_on:
                msg = (f"Blues Chaser switched ON (DEMO only): {cfg.symbol} {cfg.volume} lots, target {cfg.target:g}, "
                       f"stop {cfg.stop:g} (price), basket {cfg.basket}")
            else:
                msg = (f"Blues Chaser settings saved: {cfg.symbol} {cfg.volume} lots, target {cfg.target:g}, "
                       f"stop {cfg.stop:g}, basket {cfg.basket}")
        self.bot.log("info", msg)
        self.bot.tg.send(tg.plain("🎷", msg), kind="lab")

    def close_basket(self) -> dict:
        closed, errors = [], []
        for p in mt5_link.positions(self.bot.settings):
            if str(p.get("comment", "")).startswith(TAG):
                ok = mt5_link.close_position(p, self.bot.settings, "BluesChaser off")
                (closed if ok else errors).append(p["ticket"])
        return {"closed": closed, "errors": errors}

    # ------------------------------------------------------------------- loop
    def _log(self, kind, msg, **extra):
        if kind == "refused":                     # retries every few seconds: don't flood the log
            reason = extra.get("reason") or msg
            now = time.monotonic()
            if now - self._refusals.get(reason, -1e9) < REFUSAL_REPEAT:
                return
            self._refusals[reason] = now
        self.bot.log(kind, msg, **extra)

    def _loop(self):
        while not self._stop.is_set():
            wait = LOOP_SECONDS
            try:
                with self._step_lock:
                    self.step()
                self.last_error = ""
            except Exception as e:  # noqa: BLE001
                if str(e) != self.last_error:
                    self.bot.log("error", f"Blues Chaser: {e}")
                self.last_error = str(e)
                self.state = "error"
                wait = ERROR_WAIT
            try:                                  # pretend trades only; must never disturb the loop above
                self.paper.step()
                self.paper.error = ""
            except Exception as e:  # noqa: BLE001
                self.paper.error = str(e)
                self.paper.next_check = time.monotonic() + ERROR_WAIT
            self._stop.wait(wait)

    def step(self):
        c = self.cfg
        if not c.enabled:
            self.state = "off"
            return
        if not self.bot.running:
            self.state = "paused: bot stopped"
            return
        if kill_switch_on():
            self.state = "paused: kill switch on"
            return
        if not self.bot.settings.trading_enabled:
            self.state = "paused: trading off (TRADING_ENABLED=false)"
            return
        if self.engine is None:
            from strategies.blues_chaser import BluesChaserEngine
            self.engine = BluesChaserEngine(symbol=c.symbol, max_basket_size=c.basket, target_profit_pips=c.target,
                                            risk_per_stop_pips=c.stop, volume=c.volume, tag=TAG,
                                            connector=LinkConnector(self.bot), logger=self._log)
        self.engine.manage_basket(self.engine.get_market_price())
        self.state = "running"

    def status(self) -> dict:
        st = self.bot.live_stats().get(TAG, {})
        return {"settings": asdict(self.cfg), "state": self.state, "error": self.last_error,
                "tag": TAG, "stats": st, "paper": self.paper.status()}
