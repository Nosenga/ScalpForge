"""
"Ultimate 5 minute scalping strategy" (TikTok): first 4-hour candle range, false break back inside.

Rules (from the video's on-screen text):
1. Range = high/low of the day's first 4-hour candle (New York time), used once that candle has closed,
   until the next one starts 24 h later.
2. M5: a candle closes outside the range, then a later candle closes back inside.
3. Enter on that close, against the break (broke below -> buy; broke above -> sell). Stop at the extreme
   of the move outside the range, target 2R. Several trades a day; one open at a time.

Which 4-hour candle is "first" depends on the chart, so the start time is a setting: 17:00 New York
(HFM's first 4h candle), 19:00 (00:00 UTC in winter), 23:00 (what the video seems to mark), 00:00 (midnight).
Also tried: stop buffer 0 / 0.1 ATR, target 1/2/3R, and skipping stops under 0.5 ATR (spread eats them).

Walk-forward and costs as walkforward.py (M5, 6 windows, tune on 2, trade the next untouched).
Run from the ScalpForge folder:  .venv\\Scripts\\python.exe reports\\scripts\\range4h_test.py
Places no orders. Writes reports/range4h.csv.
"""
import csv
import itertools
import os
import sys
import time
from multiprocessing import Pool
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from scalpforge import backtest as bt  # noqa: E402
from scalpforge import costs as costs_mod  # noqa: E402
from scalpforge.config import REPORTS_DIR, Settings  # noqa: E402
from scalpforge.research import cost_kwargs, load  # noqa: E402
from scalpforge.strategies import atr  # noqa: E402
from scalpforge.walkforward import N_WINDOWS, SYMBOLS, TUNE_WINDOWS, summarize  # noqa: E402

STARTS = [17, 19, 23, 0]
GRID = [dict(zip(("start", "buf", "rr", "min_stop"), v))
        for v in itertools.product(STARTS, [0.0, 0.1], [1.0, 2.0, 3.0], [0.0, 0.5])]
AS_SHOWN = {"start": 23, "buf": 0.0, "rr": 2.0, "min_stop": 0.0}
HOLD = 72                                   # 6 hours


def range_signals(df, start, buf, min_stop, a):
    """(signal, stop distance) per candle."""
    ny = df["time"].dt.tz_localize("UTC").dt.tz_convert(ZoneInfo("America/New_York")).dt.tz_localize(None)
    shifted = ny - pd.Timedelta(hours=start)              # day starts at `start` NY time
    day = shifted.dt.floor("D").to_numpy()
    in_rng = (shifted - shifted.dt.floor("D")) < pd.Timedelta(hours=4)
    in_rng = in_rng.to_numpy()
    h, l, c = (df[k].to_numpy(float) for k in ("high", "low", "close"))
    n = len(df)
    sig, sl = np.zeros(n, int), np.full(n, np.nan)
    cur, hi, lo, full, state, ext = None, -np.inf, np.inf, False, 0, 0.0
    for i in range(n):
        if day[i] != cur:                                  # new day: build a new range
            cur, hi, lo, state = day[i], -np.inf, np.inf, 0
            full = bool(in_rng[i])                         # the range candle must be complete (data from its start)
        if in_rng[i]:
            hi, lo = max(hi, h[i]), min(lo, l[i])
            continue
        if not full or not np.isfinite(hi):
            continue
        if state == 0:
            if c[i] > hi:
                state, ext = 1, h[i]
            elif c[i] < lo:
                state, ext = -1, l[i]
            continue
        if state == 1:
            ext = max(ext, h[i])
            if c[i] < hi and c[i] > lo:                    # back inside: sell
                d = ext + buf * a[i] - c[i]
                if d > max(0.0, min_stop * a[i]):
                    sig[i], sl[i] = -1, d
                state = 0
            elif c[i] < lo:                                # straight through to the other side
                state, ext = -1, l[i]
        else:
            ext = min(ext, l[i])
            if lo < c[i] < hi:
                d = c[i] - (ext - buf * a[i])
                if d > max(0.0, min_stop * a[i]):
                    sig[i], sl[i] = 1, d
                state = 0
            elif c[i] > hi:
                state, ext = 1, h[i]
    sig[:250] = 0
    return sig, sl


def one(symbol):
    s = costs_mod.settings_with_extra(Settings.load())
    try:
        df, point = load(symbol, "M5", s, False)
    except Exception as e:  # noqa: BLE001
        print(f"skip {symbol}: {e}", flush=True)
        return None
    cost = cost_kwargs(df, symbol, costs_mod.load())
    n, a = len(df), atr(df).to_numpy()
    S = {}
    for v in GRID:
        k = (v["start"], v["buf"], v["min_stop"])
        if k not in S:
            S[k] = range_signals(df, *k, a)
    edges = [int(n * k / N_WINDOWS) for k in range(N_WINDOWS + 1)]

    def go(v, lo, hi, mult=1.0):
        sig, sl = S[(v["start"], v["buf"], v["min_stop"])]
        m = np.zeros(n, int)
        m[lo:hi] = sig[lo:hi]
        t = bt.run(df, pd.DataFrame({"signal": m, "sl": sl, "tp": v["rr"] * sl}), point, max_hold=HOLD,
                   spread_mult=mult, **({} if mult == 0 else cost))
        return np.array([x.r for x in t])

    oos, st, gr, folds = [], [], [], []
    for k in range(TUNE_WINDOWS, N_WINDOWS):
        best = None
        for v in GRID:
            r = go(v, edges[k - TUNE_WINDOWS], edges[k])
            if len(r) >= 30 and (best is None or r.mean() > best[0]):
                best = (float(r.mean()), v)
        best = best or (0.0, AS_SHOWN)
        r = go(best[1], edges[k], edges[k + 1])
        oos.append(r)
        st.append(go(best[1], edges[k], edges[k + 1], 1.5))
        gr.append(go(best[1], edges[k], edges[k + 1], 0.0))
        folds.append({"from": f"{df['time'].iloc[edges[k]]:%Y-%m-%d}", "to": f"{df['time'].iloc[edges[k + 1] - 1]:%Y-%m-%d}",
                      "picked": str(best[1]), "params": best[1], "tune_avg_r": best[0], "trades": len(r),
                      "avg_r": round(float(r.mean()), 3) if len(r) else 0.0})
    row = summarize("range4h", symbol, "M5", *(np.concatenate(z) for z in (oos, st, gr)), folds)
    lo = edges[TUNE_WINDOWS]
    for st_h in STARTS:                                    # the rules as shown, no tuning, per start time
        r = go({**AS_SHOWN, "start": st_h}, lo, n)
        g = go({**AS_SHOWN, "start": st_h}, lo, n, 0.0)
        row[f"shown_{st_h}h_trades"] = len(r)
        row[f"shown_{st_h}h_win"] = round(100 * float((r > 0).mean()), 1) if len(r) else 0.0
        row[f"shown_{st_h}h_avg_r"] = round(float(r.mean()), 3) if len(r) else 0.0
        row[f"shown_{st_h}h_gross"] = round(float(g.mean()), 3) if len(g) else 0.0
    allv = [go(v, lo, n) for v in GRID]
    row["variants_positive"] = sum(len(r) >= 30 and r.mean() > 0 for r in allv)
    row["days"] = int(df["time"].iloc[lo:].dt.date.nunique())
    print(f"{symbol:9s} {row['oos_trades']:5d} tr avg {row['avg_r']:+.3f} CI {row['ci_low']} {row['ci_high']} "
          f"shown23 {row['shown_23h_avg_r']:+.3f} gross {row['gross_avg_r']:+.3f}{'  PASS' if row['pass'] else ''}", flush=True)
    return row


if __name__ == "__main__":
    t0 = time.time()
    with Pool(6) as p:
        rows = [r for r in p.map(one, SYMBOLS) if r]
    with open(os.path.join(REPORTS_DIR, "range4h.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"done in {(time.time() - t0) / 60:.1f} min, {len(rows)} rows, pass {sum(r['pass'] for r in rows)}")
