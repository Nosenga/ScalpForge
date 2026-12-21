"""
Mean reversion (band snapback) and a Blues Chaser that uses it for direction. Full costs, walk-forward.

Part 1, "band_revert": price stretches beyond a 20-candle Bollinger (sigma) or Keltner (ATR) band, bet on the way back.
  trigger  "touch" = this candle closed outside the band; "back" = the last one did and this one closed back inside
  filter   "none"; "flat" = EMA20 within 1 ATR of EMA100 (no trend); "calm" = ATR14 not above 1.2x ATR100
  exit     stop 1 / 1.5 / 2.5 ATR; target = the middle band, or 1x / 2x the stop
Part 2, Blues Chaser on gold M1: fixed target/stop in dollars, re-entering all the time, direction from the bands
  instead of random. Results in $ per trade at 0.01 lot (gold moving $1 = $1).

6 windows, tune on 2, trade the next untouched (as walkforward.py). Places no orders.
Run from the ScalpForge folder:  .venv\\Scripts\\python.exe reports\\scripts\\mean_reversion.py
Writes reports/mean_reversion.csv and reports/blues_bands.csv.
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
from scalpforge.research import cost_kwargs, load  # noqa: E402
from scalpforge.strategies import atr, ema  # noqa: E402
from scalpforge.walkforward import N_WINDOWS, SYMBOLS, TUNE_WINDOWS, summarize  # noqa: E402

HOLD = {"M1": 60, "M5": 36, "M15": 32, "H1": 24}
SIGS = [dict(zip(("band", "k", "trigger", "filter"), x)) for x in
        itertools.product(["bollinger", "keltner"], [2.5, 3.0], ["touch", "back"], ["none", "flat", "calm"])]
EXITS = [{"sl": a, "tp": b} for a, b in itertools.product([1.0, 1.5, 2.5], ["mid", 1.0, 2.0])]
AS_DESCRIBED = ({"band": "bollinger", "k": 3.0, "trigger": "touch", "filter": "flat"}, {"sl": 1.5, "tp": "mid"})


def frame(symbol, tf, s):
    df, point = load(symbol, "M1" if tf == "M1" else "M5", s, False)
    if tf in ("M15", "H1"):
        g = df.set_index("time").resample("15min" if tf == "M15" else "1h")
        df = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                           "close": g["close"].last(), "spread": g["spread"].min()}).dropna().reset_index()
    return df.reset_index(drop=True), point


def indicators(df):
    c, a = df["close"], atr(df)
    mid_b = c.rolling(20).mean()
    return {"c": c, "a": a, "bollinger": (mid_b, c.rolling(20).std(ddof=0)), "keltner": (ema(c, 20), a),
            "none": pd.Series(True, index=df.index), "flat": (ema(c, 20) - ema(c, 100)).abs() < a,
            "calm": a <= 1.2 * atr(df, 100)}


def band_signal(I, g):
    """(signal, distance to the middle band). +1 = price is stretched below, buy the way back up."""
    mid, unit = I[g["band"]]
    z = (I["c"] - mid) / unit.where(unit > 0)
    lo, hi = z < -g["k"], z > g["k"]
    if g["trigger"] == "back":
        lo, hi = lo.shift(fill_value=False) & ~lo, hi.shift(fill_value=False) & ~hi
    s = (lo.astype(int) - hi.astype(int)).where(I[g["filter"]], 0).to_numpy()
    d = ((mid - I["c"]) * np.where(s == 0, 1, s)).to_numpy()      # can be <= 0 after a big snapback: no trade
    s = np.where((np.arange(len(s)) < 250) | (d <= 0), 0, s)
    return s, d


def one(job):
    symbol, tf = job
    s = costs_mod.settings_with_extra(Settings.load())
    try:
        df, point = frame(symbol, tf, s)
    except Exception as e:  # noqa: BLE001
        print(f"skip {symbol} {tf}: {e}", flush=True)
        return None
    cost = cost_kwargs(df, symbol, costs_mod.load())
    I, n = indicators(df), len(df)
    a = I["a"].to_numpy()
    S = [band_signal(I, g) for g in SIGS]
    edges = [int(n * k / N_WINDOWS) for k in range(N_WINDOWS + 1)]

    def go(gi, x, lo, hi, mult=1.0):
        sig, d = S[gi]
        m = np.zeros(n, int)
        m[lo:hi] = sig[lo:hi]
        sl = x["sl"] * a
        t = bt.run(df, pd.DataFrame({"signal": m, "sl": sl, "tp": d if x["tp"] == "mid" else x["tp"] * sl}), point,
                   max_hold=HOLD[tf], spread_mult=mult, **({} if mult == 0 else cost))
        return np.array([q.r for q in t])

    V = list(itertools.product(range(len(SIGS)), EXITS))
    oos, st, gr, folds = [], [], [], []
    for k in range(TUNE_WINDOWS, N_WINDOWS):
        best = None
        for gi, x in V:
            r = go(gi, x, edges[k - TUNE_WINDOWS], edges[k])
            if len(r) >= 30 and (best is None or r.mean() > best[0]):
                best = (float(r.mean()), gi, x)
        best = best or (0.0, SIGS.index(AS_DESCRIBED[0]), AS_DESCRIBED[1])
        _, gi, x = best
        r = go(gi, x, edges[k], edges[k + 1])
        oos.append(r)
        st.append(go(gi, x, edges[k], edges[k + 1], 1.5))
        gr.append(go(gi, x, edges[k], edges[k + 1], 0.0))
        folds.append({"from": f"{df['time'].iloc[edges[k]]:%Y-%m-%d}", "to": f"{df['time'].iloc[edges[k + 1] - 1]:%Y-%m-%d}",
                      "picked": f"{SIGS[gi]} {x}", "params": {**SIGS[gi], **x}, "tune_avg_r": best[0], "trades": len(r),
                      "avg_r": round(float(r.mean()), 3) if len(r) else 0.0})
    row = summarize("band_revert", symbol, tf, *(np.concatenate(z) for z in (oos, st, gr)), folds)
    lo = edges[TUNE_WINDOWS]
    f = go(SIGS.index(AS_DESCRIBED[0]), AS_DESCRIBED[1], lo, n)
    row["described_trades"], row["described_avg_r"] = len(f), round(float(f.mean()), 3) if len(f) else 0.0
    row["described_win_pct"] = round(100 * float((f > 0).mean()), 1) if len(f) else 0.0
    allv = [go(gi, x, lo, n) for gi, x in V]
    big = [r for r in allv if len(r) >= 30]
    row["variants_30plus"], row["variants_positive"] = len(big), sum(r.mean() > 0 for r in big)
    print(f"{symbol} {tf} done", flush=True)
    return row


# ------------------------------------------------------------------ Part 2: Blues Chaser on gold M1
BLUES_EXITS = [(0.5, 5), (0.5, 2.5), (1, 5), (2, 5), (2, 10), (5, 5), (5, 10), (10, 5), (10, 10)]      # target, stop in $


def blues():
    s = costs_mod.settings_with_extra(Settings.load())
    df, point = frame("XAUUSD", "M1", s)
    cost = cost_kwargs(df, "XAUUSD", costs_mod.load())
    I, n = indicators(df), len(df)
    edges = [int(n * k / N_WINDOWS) for k in range(N_WINDOWS + 1)]
    mid, sd = I["bollinger"]
    z = ((I["c"] - mid) / sd.where(sd > 0)).to_numpy()
    rng = np.random.default_rng(1)
    warm = np.arange(n) < 250
    rules = {"random (now)": rng.choice([-1, 1], n),
             "always in, toward the middle band": -np.sign(np.nan_to_num(z)).astype(int),
             "always in, away from the middle band": np.sign(np.nan_to_num(z)).astype(int)}
    for k in (2.0, 2.5, 3.0):
        rules[f"only beyond {k:g} sigma, snapback"] = np.where(z < -k, 1, np.where(z > k, -1, 0))
    for f in ("flat", "calm"):
        rules[f"only beyond 3 sigma, snapback, {f} market"] = np.where(I[f], rules["only beyond 3 sigma, snapback"], 0)
    rules["only beyond 3 sigma, random direction"] = np.where(np.abs(np.nan_to_num(z)) > 3, rng.choice([-1, 1], n), 0)
    rules = {k: np.where(warm, 0, v) for k, v in rules.items()}

    def go(sig, tp, sl, lo, hi, mult=1.0):
        m = np.zeros(n, int)
        m[lo:hi] = sig[lo:hi]
        t = bt.run(df, pd.DataFrame({"signal": m, "sl": float(sl), "tp": float(tp)}), point, max_hold=6000,
                   spread_mult=mult, **({} if mult == 0 else cost))
        return np.array([q.r for q in t]) * sl                 # R x stop = dollars at 0.01 lot

    out = []

    def add(rule, exits, r, g, wins):
        se = r.std(ddof=1) / np.sqrt(len(r)) if len(r) > 1 else 0
        out.append({"rule": rule, "exit": exits, "trades": len(r), "win_pct": round(100 * float((r > 0).mean()), 1),
                    "usd_per_trade": round(float(r.mean()), 3), "ci_low": round(float(r.mean() - 1.96 * se), 3),
                    "ci_high": round(float(r.mean() + 1.96 * se), 3), "before_costs": round(float(g.mean()), 3),
                    "windows_positive": wins, "total_usd": round(float(r.sum()), 0)})
    for name, sig in rules.items():
        parts = [go(sig, .5, 5, edges[k], edges[k + 1]) for k in range(TUNE_WINDOWS, N_WINDOWS)]
        add(name, "current: 0.5 target, 5 stop", np.concatenate(parts), go(sig, .5, 5, edges[TUNE_WINDOWS], n, 0.0),
            f"{sum(p.mean() > 0 for p in parts if len(p))}/4")
        parts, gross = [], []
        for k in range(TUNE_WINDOWS, N_WINDOWS):
            sc = [(go(sig, *x, edges[k - TUNE_WINDOWS], edges[k]), x) for x in BLUES_EXITS]
            x = max(((r.mean(), x) for r, x in sc if len(r) >= 20), default=(0, (.5, 5)))[1]
            parts.append(go(sig, *x, edges[k], edges[k + 1]))
            gross.append(go(sig, *x, edges[k], edges[k + 1], 0.0))
        add(name, "best target/stop picked per window", np.concatenate(parts), np.concatenate(gross),
            f"{sum(p.mean() > 0 for p in parts if len(p))}/4")
    return out


def save(name, rows):
    with open(os.path.join(REPORTS_DIR, name), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


if __name__ == "__main__":
    t0 = time.time()
    b = blues()
    save("blues_bands.csv", b)
    print(pd.DataFrame(b).to_string(), flush=True)
    syms = ["XAUUSD"] + [x for x in SYMBOLS if x != "XAUUSD"]
    with Pool(6) as p:
        rows = [r for r in p.imap_unordered(one, [(x, tf) for x in syms for tf in HOLD]) if r]
    save("mean_reversion.csv", rows)
    print(f"done in {(time.time() - t0) / 60:.1f} min, {len(rows)} rows, pass {sum(r['pass'] for r in rows)}")
