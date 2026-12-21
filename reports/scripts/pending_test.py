"""
Pending orders vs market orders, walk-forward with full costs.

Question: does ScalpForge do better entering its signals with a buy/sell LIMIT (wait for a
better price) or a buy/sell STOP (wait for confirmation) than at market, as it does now?

For each strategy, symbol and timeframe, on the same 6 windows as walkforward.py:
1. pick the setup (stop, target, spread filter, session) with MARKET entries on the 2 windows before;
2. keep that setup and pick the order distance (x ATR) and expiry for limits and for stops, same 2 windows;
3. trade all three, untouched, on the next window. So only the entry differs.
Plus "range_stop": the Donchian breakout with a stop order resting AT the 20-candle high/low before it
breaks (renewed every candle), against waiting for the close and buying at market.

Run from the ScalpForge folder:  .venv\\Scripts\\python.exe reports\\scripts\\pending_test.py
Places no orders. Writes reports/pending_orders.csv (report: reports/pending_orders.md).
"""
import csv
import itertools
import os
import sys
import time
from multiprocessing import Pool

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from scalpforge import backtest as bt  # noqa: E402
from scalpforge import costs as costs_mod  # noqa: E402
from scalpforge.config import REPORTS_DIR, Settings  # noqa: E402
from scalpforge.research import DEFAULT, MAX_HOLD, MIN_TUNE_TRADES, TFS, WARMUP, cost_kwargs, load, variants  # noqa: E402
from scalpforge.strategies import STRATEGIES, _session_mask, atr, ema, signals  # noqa: E402
from scalpforge.walkforward import N_WINDOWS, SYMBOLS, TUNE_WINDOWS, summarize  # noqa: E402

ORDERS = {"limit": [{"off": a, "exp": x} for a, x in itertools.product([0.25, 0.5, 1.0], [3, 12])],
          "stop": [{"off": a, "exp": x} for a, x in itertools.product([0.1, 0.25, 0.5], [3, 12])]}


def range_signals(df, v):
    """Every candle: is a stop order waiting at the 20-candle high/low for the next candle? (touch_levels rules)"""
    a, c = atr(df), df["close"]
    hot = (a > a.rolling(100).median()).to_numpy()
    e50, hi, lo = ema(c, 50), df["high"].rolling(20).max(), df["low"].rolling(20).min()
    nxt = df["open"].shift(-1)
    up = hot & (hi > e50).to_numpy() & (nxt < hi).to_numpy()
    dn = hot & (lo < e50).to_numpy() & (nxt > lo).to_numpy()
    side = np.where(up & dn, np.where((hi - nxt) <= (nxt - lo), 1, -1), up.astype(int) - dn.astype(int))
    side = np.where(_session_mask(df, v["session"]) & (np.arange(len(df)) >= 210), side, 0)
    off = np.where(side == 1, hi - nxt, nxt - lo)      # buy stop at high + spread = triggers when the bid breaks the high
    sl = v["sl_atr"] * a
    return pd.DataFrame({"signal": side, "sl": sl, "tp": v["rr"] * sl}), off


class Slice:
    def __init__(self, df, first, point, strategy, tf, cost):
        self.df, self.first, self.point, self.strategy, self.tf, self.cost = df, first, point, strategy, tf, dict(cost)
        if "roll" in self.cost:
            self.cost["roll"] = df["roll"].to_numpy(float)
        self.atr, self.cache = atr(df).to_numpy(), {}

    def go(self, mode, v, o=None, mult=1.0, optimistic=False):
        """-> (R per trade, orders placed)"""
        kw = dict(max_hold=MAX_HOLD[self.tf], max_spread_frac=v["spread_frac"], spread_mult=mult,
                  first_signal=self.first, **({} if mult == 0 else self.cost))
        key = (mode == "range_stop", v["sl_atr"], v["rr"], v["session"])
        if key not in self.cache:
            self.cache[key] = range_signals(self.df, v) if key[0] else \
                (signals(self.df, self.strategy, v["sl_atr"], v["rr"], v["session"]), None)
        sig, off = self.cache[key]
        if mode == "market":
            tr = bt.run(self.df, sig, self.point, **kw)
            return np.array([t.r for t in tr]), len(tr)
        if mode == "range_stop":
            tr, placed = bt.run_pending(self.df, sig, self.point, "stop", off, expiry=1, optimistic=optimistic, **kw)
        else:
            tr, placed = bt.run_pending(self.df, sig, self.point, mode, o["off"] * self.atr, expiry=o["exp"],
                                        optimistic=optimistic, **kw)
        return np.array([t.r for t in tr]), placed


def pick(sl, mode, options):
    """options: list of (variant, order settings). Best average R with enough trades on the tuning slice."""
    best = None
    for v, o in options:
        r, _ = sl.go(mode, v, o)
        if len(r) >= MIN_TUNE_TRADES and (best is None or r.mean() > best[0]):
            best = (float(r.mean()), v, o)
    return best or (0.0, *options[0])


def one(job):
    symbol, tf = job
    s = costs_mod.settings_with_extra(Settings.load())
    try:
        df, point = load(symbol, tf, s, False)
    except Exception as e:  # noqa: BLE001
        print(f"skip {symbol} {tf}: {e}", flush=True)
        return []
    cost = cost_kwargs(df, symbol, costs_mod.load())
    n = len(df)
    edges = [int(n * k / N_WINDOWS) for k in range(N_WINDOWS + 1)]
    out = []
    for strategy in STRATEGIES:
        modes = ["market", "limit", "stop"] + (["range_stop"] if strategy == "donchian_break" else [])
        acc = {m: {k: [] for k in ("r", "stress", "gross", "opt", "folds")} | {"placed": 0} for m in modes}
        for k in range(TUNE_WINDOWS, N_WINDOWS):
            a, b, c = edges[k - TUNE_WINDOWS], edges[k], edges[k + 1]
            w = max(0, b - WARMUP)
            tune = Slice(df.iloc[a:b].reset_index(drop=True), 0, point, strategy, tf, cost)
            test = Slice(df.iloc[w:c].reset_index(drop=True), b - w, point, strategy, tf, cost)
            vs = list(variants(strategy))
            mk = pick(tune, "market", [(DEFAULT, None)] + [(v, None) for v in vs])
            for m in modes:
                ins, v, o = (mk if m == "market" else pick(tune, m, [(v, None) for v in vs]) if m == "range_stop"
                             else pick(tune, m, [(mk[1], x) for x in ORDERS[m]]))
                r, placed = test.go(m, v, o)
                A = acc[m]
                A["r"].append(r)
                A["placed"] += placed
                A["stress"].append(test.go(m, v, o, mult=1.5)[0])
                A["gross"].append(test.go(m, v, o, mult=0.0)[0])
                A["opt"].append(test.go(m, v, o, optimistic=True)[0] if m != "market" else r)
                A["folds"].append({"from": f"{df['time'].iloc[b]:%Y-%m-%d}", "to": f"{df['time'].iloc[c - 1]:%Y-%m-%d}",
                                   "picked": f"{v} {o or ''}", "params": {**v, **(o or {})}, "tune_avg_r": ins,
                                   "trades": len(r), "avg_r": round(float(r.mean()), 3) if len(r) else 0.0})
        for m in modes:
            A = acc[m]
            opt = np.concatenate(A["opt"])
            row = summarize(strategy, symbol, tf, *(np.concatenate(A[k]) for k in ("r", "stress", "gross")), A["folds"])
            out.append({"entry": m, **row, "placed": A["placed"],
                        "fill_pct": round(100 * row["oos_trades"] / A["placed"], 1) if A["placed"] else 0.0,
                        "optimistic_avg_r": round(float(opt.mean()), 3) if len(opt) else 0.0})
    print(f"{symbol} {tf} done", flush=True)
    return out


if __name__ == "__main__":
    t0 = time.time()
    syms = sys.argv[1].split(",") if len(sys.argv) > 1 else SYMBOLS
    with Pool(6) as p:
        rows = [r for part in p.imap_unordered(one, [(x, tf) for x in syms for tf in TFS]) for r in part]
    path = os.path.join(REPORTS_DIR, "pending_orders.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"done in {(time.time() - t0) / 60:.1f} min, {len(rows)} rows, pass {sum(r['pass'] for r in rows)}")
