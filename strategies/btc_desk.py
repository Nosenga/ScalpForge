"""
AI Desk for Bitcoin, version 2 (2027-01-01). PAPER ONLY: this module has no way to send an order.

Why it exists: the M5 Asian-range desk lost after costs in every year from 2018 to 2026 on Bitcoin (-0.14R a trade
over 2,680 trades; +0.02R before costs). The spread eats a 5-minute setup, so this desk waits for bigger moves.

Two desks, both on Binance candles (free, no key), filled at HFM prices with HFM's spread, slippage and swap:

    swing   4h close beyond the previous 55-bar high/low; stop 2 x ATR(14), target 3R, at most 10 days
    day     1h close beyond the previous 55-bar high/low; stop 2 x ATR(14), leaves on a close beyond the opposite
            10-bar channel, at most 24 hours

Who does what:
    SCAN    finds the breakout and proposes the stop
    FLOW    real buyers minus sellers: net taker volume on Binance over the last 24 h must agree with the trade
    CROWD   funding rate: no buying when it is in the top 10% of its last 90 days (everyone is already long),
            no selling when it is in the bottom 10%
    VET     last closed daily candle above its 50-day average = buys only, below = sells only
    SIZE    lot for the chosen risk %, and what the broker's minimum lot would really risk
    RISK    no new trades on Saturday or Sunday (UTC); spread at most 25% of the stop; one trade at a time
    CHIEF   zero vetoes and at least 3 approvals
    FILLS   keeps the paper trade in state/btc_desk.json, so it survives a restart

Each desk has a "core" twin without FLOW, CROWD, VET and the weekend rule, to show whether those agents earn their place.

HONEST STATUS: NOT PROVEN. The swing desk was chosen on 2018-2023 and made +0.21R a trade on 2024-2026 (83 trades,
t 1.04, better than 89% of random entries); the pass mark was t 1.5 and 95%. The day desk was picked AFTER seeing those
years, so its better number (+0.32R, 187 trades) counts for less. Details: reports/ai_desk_btc.md. Don't tune it.

If ScalpForge was off, the rules are replayed on the candles that were missed (up to 14 days), so the record has no gaps.
"""

from __future__ import annotations

import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import pandas as pd

from strategies import ai_desk as ad

SYMBOL = "BTCUSD"
PAIR = "BTCUSDT"
SPOT = ("https://data-api.binance.vision", "https://api.binance.com")
FUNDING = "https://fapi.binance.com/fapi/v1/fundingRate?symbol=BTCUSDT&limit=600"
KINDS = {"swing": {"tf": "4h", "hours": 4, "exit": "target", "max_bars": 60},
         "day": {"tf": "1h", "hours": 1, "exit": "trail", "max_bars": 24}}
DESKS = {"btc swing full": ("swing", True), "btc swing core": ("swing", False),
         "btc day full": ("day", True), "btc day core": ("day", False)}
KEYS = {"btc swing full": "ai_desk_btc_swing:BTCUSD:H4", "btc swing core": "ai_desk_btc_swing_core:BTCUSD:H4",
        "btc day full": "ai_desk_btc_day:BTCUSD:H1", "btc day core": "ai_desk_btc_day_core:BTCUSD:H1"}
CHANNEL, TRAIL, STOP_ATR, TARGET_R = 55, 10, 2.0, 3.0
CATCH_UP = timedelta(days=14)
JUDGE_TRADES, FINAL_TRADES, FINAL_T = 40, 100, 1.5
RULE = (f"Bitcoin desks: after {JUDGE_TRADES} closed trades, an average at or below 0R after costs = switch off. "
        f"Above 0R = stay on paper until {FINAL_TRADES} trades, then it needs t {FINAL_T}. No tuning")


# ------------------------------------------------------------------ free market data (Binance, no key)
def _get(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    return json.loads(urllib.request.urlopen(req, timeout=10).read())


def klines(tf: str, get: Callable = _get, limit: int = 1000) -> pd.DataFrame:
    """Candles, oldest first: time (UTC open), open, high, low, close, volume, taker_buy, end (UTC close)."""
    err: Optional[Exception] = None
    for host in SPOT:
        try:
            raw = get(f"{host}/api/v3/klines?symbol={PAIR}&interval={tf}&limit={limit}")
            d = pd.DataFrame([[x[0], x[1], x[2], x[3], x[4], x[5], x[9]] for x in raw],
                             columns=["time", "open", "high", "low", "close", "volume", "taker_buy"]).astype(float)
            d["time"] = pd.to_datetime(d["time"], unit="ms").astype("datetime64[ns]")
            d["end"] = d["time"] + pd.Timedelta({"1h": "1h", "4h": "4h", "1d": "1D"}[tf])
            return d
        except Exception as e:  # noqa: BLE001  (try the second host)
            err = e
    raise RuntimeError(f"Binance {tf} candles not available: {type(err).__name__}")


def funding(get: Callable = _get) -> Optional[pd.Series]:
    """Funding rates indexed by UTC time, or None (CROWD then abstains)."""
    try:
        raw = get(FUNDING)
        t = pd.to_datetime([int(x["fundingTime"]) for x in raw], unit="ms").floor("min").astype("datetime64[ns]")
        return pd.Series([float(x["fundingRate"]) for x in raw], index=t).sort_index()
    except Exception:  # noqa: BLE001
        return None


# ------------------------------------------------------------------ agents (c = candles closed so far, last one decides)
def prepare(bars: pd.DataFrame, hours: int) -> pd.DataFrame:
    """Adds everything SCAN, FLOW and the trail exit need; each row uses only candles up to itself."""
    d = bars.copy()
    d["atr"] = ad.atr(d)
    d["hi"], d["lo"] = d["high"].rolling(CHANNEL).max().shift(), d["low"].rolling(CHANNEL).min().shift()
    d["thi"], d["tlo"] = d["high"].rolling(TRAIL).max().shift(), d["low"].rolling(TRAIL).min().shift()
    d["flow"] = (2 * d["taker_buy"] - d["volume"]).rolling(24 // hours).sum()
    return d


def scan_agent(row) -> ad.AgentResult:
    if not np.isfinite(row.hi) or not np.isfinite(row.lo):
        return ad.AgentResult("scan", ad.ABSTAIN, "not enough candles", {"direction": None})
    way = "BUY" if row.close > row.hi else "SELL" if row.close < row.lo else None
    if way is None:
        return ad.AgentResult("scan", ad.ABSTAIN, f"close {row.close:.0f} is inside {row.lo:.0f}-{row.hi:.0f}",
                              {"direction": None})
    stop = STOP_ATR * float(row.atr)
    return ad.AgentResult("scan", ad.APPROVE, f"{way}: close {row.close:.0f} broke the {CHANNEL}-candle "
                          f"{'high' if way == 'BUY' else 'low'}, stop {stop:.0f} away",
                          {"direction": way, "close": float(row.close), "stop_distance": round(stop, 2)})


def flow_agent(way: str, flow: float) -> ad.AgentResult:
    if not np.isfinite(flow):
        return ad.AgentResult("flow", ad.ABSTAIN, "no volume data")
    ok = flow > 0 if way == "BUY" else flow < 0
    return ad.AgentResult("flow", ad.APPROVE if ok else ad.VETO,
                          f"24 h net {'buying' if flow > 0 else 'selling'} of {abs(flow):,.0f} BTC "
                          f"{'agrees with' if ok else 'is against'} {way}", {"net_btc": round(float(flow), 1)})


def crowd_agent(way: str, rates: Optional[pd.Series], end: pd.Timestamp) -> ad.AgentResult:
    r = None if rates is None else rates[rates.index <= end].tail(270)          # 90 days of 8-hour rates
    if r is None or len(r) < 90 or end - r.index[-1] > pd.Timedelta("1D"):
        return ad.AgentResult("crowd", ad.ABSTAIN, "no funding data")
    pct = float(r.rank(pct=True).iloc[-1])
    bad = pct >= .9 if way == "BUY" else pct <= .1
    return ad.AgentResult("crowd", ad.VETO if bad else ad.APPROVE,
                          f"funding {r.iloc[-1] * 100:.4f}% is higher than {pct * 100:.0f}% of the last 90 days"
                          + (f": too many are already {'long' if way == 'BUY' else 'short'}" if bad else ""),
                          {"funding": float(r.iloc[-1]), "percentile": round(pct, 3)})


def vet_agent(way: str, daily: pd.DataFrame, end: pd.Timestamp) -> ad.AgentResult:
    c = daily.loc[daily["end"] <= end, "close"].tail(50)
    if len(c) < 50:
        return ad.AgentResult("vet", ad.ABSTAIN, "not enough daily candles")
    up = bool(c.iloc[-1] > c.mean())
    ok = up == (way == "BUY")
    return ad.AgentResult("vet", ad.APPROVE if ok else ad.VETO,
                          f"daily close {c.iloc[-1]:.0f} is {'above' if up else 'below'} its 50-day average {c.mean():.0f}")


def risk_agent(end: pd.Timestamp, stop: float, spread: float, weekend_rule: bool) -> ad.AgentResult:
    if weekend_rule and end.dayofweek >= 5:
        return ad.AgentResult("risk", ad.VETO, "weekend: no new Bitcoin trades on Saturday or Sunday (UTC)")
    if spread > .25 * stop:
        return ad.AgentResult("risk", ad.VETO, f"spread {spread:.0f} is over 25% of the {stop:.0f} stop")
    return ad.AgentResult("risk", ad.APPROVE, f"spread {spread:.0f} is {spread / stop * 100:.1f}% of the stop, no open trade")


def decide(row, full: bool, daily, rates, spread: float, account: Dict, meta: Dict, max_lot: float,
           risk_percent: float) -> Dict[str, Any]:
    """Every agent's vote on one closed candle."""
    end = row.end
    scan = scan_agent(row)
    way, res = scan.data.get("direction"), [scan]
    if way:
        stop = scan.data["stop_distance"]
        off = lambda n: ad.AgentResult(n, ad.ABSTAIN, "switched off")  # noqa: E731
        res += ([ad.safe("flow", flow_agent, way, float(row.flow)), ad.safe("crowd", crowd_agent, way, rates, end),
                 ad.safe("vet", vet_agent, way, daily, end)] if full else [off("flow"), off("crowd"), off("vet")])
        res.append(ad.safe("size", ad.size_agent, stop, float(account.get("balance", 0)), meta, max_lot, risk_percent, 1e9))
        res.append(risk_agent(end, stop, spread, full))
    # approvals SIZE can't give (no balance known) must not change which trades the test takes
    chief = ad.chief_agent(res, 3 if full else 2) if way else ad.AgentResult("chief", ad.ABSTAIN, "no setup")
    return {"symbol": SYMBOL, "setup": "btc_breakout", "candle": str(row.time), "results": res, "chief": chief,
            "order": {"symbol": SYMBOL, "action": way, "sl_distance": scan.data["stop_distance"]}
            if chief.verdict == ad.APPROVE else None}


# ------------------------------------------------------------------ paper trade replay on HFM 5-minute candles
def mid_prices(m5: pd.DataFrame, point: float) -> pd.DataFrame:
    """HFM candles are bid prices; shift them to the middle. 'sp' is the spread in price."""
    d = m5.copy()
    d["sp"] = d["spread"] * point
    for k in ("open", "high", "low", "close"):
        d[k] = d[k] + d["sp"] / 2
    return d


def scan_exit(t: Dict[str, Any], m5: pd.DataFrame, until: pd.Timestamp) -> Optional[Dict[str, Any]]:
    """First stop or target touched on 5-minute candles in [t.checked, until). Stop first if both are in one candle."""
    d = m5[(m5["time"] >= pd.Timestamp(t["checked"])) & (m5["time"] < until)]
    s, tp = t["side"], t.get("tp")
    sl = (d["low"] <= t["sl"]) if s == 1 else (d["high"] >= t["sl"])
    hit = (d["high"] >= tp if s == 1 else d["low"] <= tp) if tp else sl & False
    both = np.flatnonzero((sl | hit).to_numpy())
    if not len(both):
        return None
    x = d.iloc[both[0]]
    if bool(sl.iloc[both[0]]):
        return {"time": x.time, "price": min(t["sl"], x.open) if s == 1 else max(t["sl"], x.open), "why": "stop loss"}
    return {"time": x.time, "price": tp, "why": "take profit"}


def settle(t: Dict[str, Any], out: Dict[str, Any], cost: Dict[str, float]) -> Dict[str, float]:
    """R after and before costs: spread once, slippage on entry and exit, swap for the days held."""
    days = (pd.Timestamp(out["time"]) - pd.Timestamp(t["opened"])) / pd.Timedelta("1D")
    swap = max(0.0, -float(cost.get("swap_long" if t["side"] == 1 else "swap_short", 0.0))) * days
    gross = (out["price"] - t["entry"]) * t["side"] / t["risk"]
    c = (t["spread"] * float(cost.get("spread_factor", 1.0)) + 2 * float(cost.get("slip", 0.0)) + swap) / t["risk"]
    return {"r": gross - c, "gross": gross, "cost": c, "days": days}


class BtcDesk:
    """Called by AIDeskRunner.tick on every poll; does its work once per 5-minute candle."""

    def __init__(self, runner, get: Callable = _get, cost: Optional[Dict[str, float]] = None):
        self.runner, self.bot, self.cfg, self.get = runner, runner.bot, runner.cfg, get
        self.path = os.path.join(runner.state_dir, "btc_desk.json")
        if cost is None:
            from scalpforge import costs
            cost = costs.load().get(SYMBOL) or {"spread_factor": 1.013, "slip": 7.7, "swap_long": -9.8, "swap_short": -4.9}
        self.cost = cost
        self.names = [d for d, (_, full) in DESKS.items() if full or self.cfg.compare]
        self.state: Dict[str, Any] = {}
        self.last: Dict[str, Dict[str, Any]] = {}
        self.error = ""
        self._next = datetime.min.replace(tzinfo=timezone.utc)
        self._data: Dict[str, Any] = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                self.state = json.load(f)
        except (OSError, ValueError):
            pass

    def _save(self) -> None:
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.state, f, indent=1, default=str)
        os.replace(self.path + ".tmp", self.path)

    def _market(self, now: pd.Timestamp) -> Dict[str, Any]:
        """Binance data, refetched once an hour (after a new 1h candle closed)."""
        hour = now.floor("h")
        if self._data.get("hour") != hour:
            d = {k: klines(k, self.get) for k in ("1h", "4h", "1d")}
            if d["1h"]["end"].iloc[-1] < hour:
                raise RuntimeError("Binance has not published the last hour yet")
            d = {k: v[v["end"] <= now].reset_index(drop=True) for k, v in d.items()}
            self._data = {"hour": hour, "daily": d["1d"], "funding": funding(self.get),
                          "swing": prepare(d["4h"], 4), "day": prepare(d["1h"], 1)}
        return self._data

    def step(self, now: Optional[datetime] = None) -> List[str]:
        """Process everything that closed since the last call. Returns the desks that voted."""
        now = now or datetime.now(timezone.utc)
        if now < self._next:
            return []
        self._next = now + timedelta(seconds=60)                                  # after an error: retry in a minute
        t = pd.Timestamp(now).tz_convert("UTC").tz_localize(None)
        from scalpforge import mt5_link
        s = self.bot.settings
        data = self._market(t)
        meta = mt5_link.symbol_meta(SYMBOL, s)
        oldest = min([pd.Timestamp(x["bar"]) for x in self.state.values()] + [t])
        gap = min(t - oldest, CATCH_UP) + pd.Timedelta("1h")
        m5 = mid_prices(mt5_link.rates(SYMBOL, "M5", int(gap / pd.Timedelta("5min")) + 30, s), meta["point"])
        voted = []
        for desk in self.names:
            if self._advance(desk, t, data, m5, mt5_link.account(), meta):
                voted.append(desk)
        self._save()
        nxt = (t.floor("5min") + pd.Timedelta("5min") + pd.Timedelta("4s")).tz_localize("UTC").to_pydatetime()
        self._next = nxt
        return voted

    def _advance(self, desk: str, now: pd.Timestamp, data: Dict, m5: pd.DataFrame, account: Dict, meta: Dict) -> bool:
        kind, full = DESKS[desk]
        k, bars = KINDS[kind], data[kind]
        st = self.state.get(desk)
        if st is None or now - pd.Timestamp(st["bar"]) > CATCH_UP:
            if st and st.get("open"):
                self.bot.log("info", f"AI Desk {desk}: paper trade void, ScalpForge was off for more than 14 days")
            st = self.state[desk] = {"bar": str(bars["end"].iloc[-1]), "open": None,                # start from now
                                     "started": (st or {}).get("started") or now.date().isoformat()}
        voted = False
        for row in bars[bars["end"] > pd.Timestamp(st["bar"])].itertuples(index=False):
            quote = m5[m5["time"] >= row.end].head(1)
            if not len(quote):
                break                                       # HFM has no price after this candle yet: try again later
            q = quote.iloc[0]
            if st["open"]:
                self._check(desk, st, m5, row.end)
            if st["open"]:
                o = st["open"]
                o["bars"] += 1
                trail = k["exit"] == "trail" and (row.close < row.tlo if o["side"] == 1 else row.close > row.thi)
                if trail or o["bars"] >= k["max_bars"]:
                    self._close(desk, st, {"time": q.time, "price": float(q.open),
                                           "why": "trend broke" if trail else "time exit"})
            if st["open"]:
                o = st["open"]
                dec = {"symbol": SYMBOL, "setup": "btc_breakout", "candle": str(row.time), "order": None,
                       "results": [ad.AgentResult("scan", ad.ABSTAIN, f"holding a {'BUY' if o['side'] == 1 else 'SELL'} "
                                                  f"from {o['entry']:.0f}, stop {o['sl']:.0f}", {"direction": None})],
                       "chief": ad.AgentResult("chief", ad.ABSTAIN, "trade open, no new one")}
            else:
                dec = decide(row, full, data["daily"], data["funding"], float(q.sp), account, meta,
                             self.bot.settings.max_lot, self.cfg.risk_percent)
                if dec["order"] and q.time - row.end > pd.Timedelta("1h"):
                    dec["order"], dec["chief"] = None, ad.AgentResult("chief", ad.ABSTAIN, "HFM had no price at the candle close")
                if dec["order"]:
                    self._open(desk, st, dec, q, k, now)
            st["bar"] = str(row.end)
            voted = True
            self._publish(desk, dec, now)
        if st["open"]:
            self._check(desk, st, m5, now.floor("5min"))    # closed 5-minute candles only
        return voted

    def _open(self, desk: str, st: Dict, dec: Dict, q, k: Dict, now: pd.Timestamp) -> None:
        way, risk, e = dec["order"]["action"], float(dec["order"]["sl_distance"]), float(q.open)
        s = 1 if way == "BUY" else -1
        st["open"] = {"side": s, "entry": e, "risk": risk, "sl": e - s * risk, "spread": float(q.sp), "bars": 0,
                      "tp": e + s * TARGET_R * risk if k["exit"] == "target" else None,
                      "opened": str(q.time), "checked": str(q.time)}
        late = " (replayed: ScalpForge was off)" if now - q.time > pd.Timedelta("15min") else ""
        self.bot.log("paper", f"AI Desk {desk}: paper {way} {SYMBOL} @ {e:.0f}, stop {st['open']['sl']:.0f}, "
                     + (f"target {st['open']['tp']:.0f}" if st["open"]["tp"] else "trailing exit")
                     + f", opened {q.time:%d %b %H:%M} UTC{late} (no order)", job=KEYS[desk])

    def _check(self, desk: str, st: Dict, m5: pd.DataFrame, until: pd.Timestamp) -> None:
        out = scan_exit(st["open"], m5, until)
        if out:
            self._close(desk, st, out)
        else:
            st["open"]["checked"] = str(max(until, pd.Timestamp(st["open"]["checked"])))

    def _close(self, desk: str, st: Dict, out: Dict) -> None:
        x = settle(st["open"], out, self.cost)
        st["open"] = None
        self.bot.log("paper_exit", f"AI Desk {desk}: paper trade closed ({out['why']}) after {x['days']:.1f} days: "
                     f"{x['r']:+.2f}R after costs, {x['gross']:+.2f}R before", job=KEYS[desk], r=round(x["r"], 4),
                     r_gross=round(x["gross"], 4), cost_r=round(x["cost"], 4))

    def _publish(self, desk: str, dec: Dict, now: pd.Timestamp) -> None:
        fill = {"success": True, "paper": True} if dec["order"] else None
        ad.log_decision(dec, self.runner.log_path, "paper", fill, desk=desk)
        self.runner.feed.appendleft(self.runner.feed_item({
            "time": now.tz_localize("UTC").isoformat(timespec="seconds"), "candle": dec["candle"], "symbol": SYMBOL,
            "desk": desk, "setup": dec["setup"], "mode": "paper", "agents": [ad.asdict(r) for r in dec["results"]],
            "chief": ad.asdict(dec["chief"]), "fill": fill}))
        self.last[f"{SYMBOL} {desk}"] = dec

    def status(self) -> Dict[str, Any]:
        """Same shape as the other desks, so the dashboard can draw them."""
        out = {}
        for desk in self.names:
            kind, full = DESKS[desk]
            res = ad.paper_results(self.runner.events_path, KEYS[desk])
            st = self.state.get(desk) or {}
            out[f"{SYMBOL} {desk}"] = {
                "symbol": SYMBOL, "desk": desk, "setup": "btc_breakout", "tf": KINDS[kind]["tf"], "key": KEYS[desk],
                "agents": ["SCAN", "FLOW", "CROWD", "VET", "SIZE", "RISK"] if full else ["SCAN", "SIZE", "RISK"],
                "open": st.get("open"), "kill_rule": verdict(res, st.get("started")),
                "paper_account": ad.paper_account(res, self.cfg.paper_balance, self.cfg.paper_risk_percent,
                                                  self.cfg.paper_currency)}
        return out


def verdict(results: List[Dict[str, Any]], started: Optional[str]) -> Dict[str, Any]:
    """Judged by number of trades, not days: these desks trade once or twice a week at most."""
    r = np.array([x["r"] for x in results], float)
    n = len(r)
    avg = float(r.mean()) if n else None
    t = float(avg / (r.std(ddof=1) / np.sqrt(n))) if n > 2 and r.std(ddof=1) > 0 else None
    need = JUDGE_TRADES if n < JUDGE_TRADES else FINAL_TRADES
    out = {"trading_days": n, "days_needed": need, "unit": "trades", "trades": n, "started": started, "rule": RULE,
           "avg_r": None if avg is None else round(avg, 3), "t": None if t is None else round(t, 2)}
    if n < JUDGE_TRADES:
        out.update(status="collecting", text=f"{n} of {JUDGE_TRADES} trades: too early to judge")
    elif avg <= 0 or (n >= FINAL_TRADES and (t or 0) < FINAL_T):
        out.update(status="kill", text=f"Failed: {avg:+.3f}R over {n} trades. Set AI_DESK_BTC=off")
    elif n < FINAL_TRADES:
        out.update(status="collecting", text=f"Ahead so far ({avg:+.3f}R), needs {FINAL_TRADES} trades")
    else:
        out.update(status="pass", text=f"Passed: {avg:+.3f}R, t {t:.2f} over {n} trades (still paper)")
    return out
