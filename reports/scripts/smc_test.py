"""
Price action (SMC) walk-forward with full costs: ScriptForge's "SMC & Price Action"
indicator rules (scalpforge.strategies.smc_signals), default inputs.

Entry at the next candle's open after the setup candle closes, stop 0.3 ATR beyond
the zone (as the indicator draws it), target = 1R, 2R or 3R (the indicator's TP1-3),
time exit after MAX_HOLD candles. Tuned per window on the 2 windows before
(target, spread filter, session), then traded untouched: same method as walkforward.py.
M15 is built from the M5 candles.

Run from the ScalpForge folder:  .venv\\Scripts\\python.exe reports\\scripts\\smc_test.py
Places no orders. Writes reports/smc_test.csv and reports/smc_test.md.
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
from scalpforge.strategies import SESSIONS, smc_signals  # noqa: E402
from scalpforge.walkforward import N_WINDOWS, TUNE_WINDOWS, summarize  # noqa: E402

HOLD = {"M1": 120, "M5": 72, "M15": 48}          # 2 h, 6 h, 12 h
GRID = {"rr": [1.0, 2.0, 3.0], "spread_frac": [1.0, 0.2], "session": ["all", "london_ny"]}
VARIANTS = [dict(zip(GRID, v)) for v in itertools.product(*GRID.values())]
SYMBOLS = costs_mod.MAIN + list(costs_mod.EXTRA)


def frame(symbol, tf, s):
    df, point = load(symbol, "M5" if tf == "M15" else tf, s, False)
    if tf == "M15":
        g = df.set_index("time").resample("15min", label="left", closed="left")
        df = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                           "close": g["close"].last(), "spread": g["spread"].min()}).dropna().reset_index()
    return df.reset_index(drop=True), point


def run(df, point, sig0, stop, v, tf, cost, lo, hi, mult=1.0):
    h = df["time"].dt.hour.to_numpy()
    a, b = SESSIONS[v["session"]]
    keep = np.zeros(len(df), bool)
    keep[lo:hi] = True
    if v["session"] != "all":
        keep &= (h >= a) & (h < b)
    sig = pd.DataFrame({"signal": np.where(keep, sig0, 0), "sl": stop, "tp": stop * v["rr"]})
    kw = {} if mult == 0 else dict(cost)
    tr = bt.run(df, sig, point, max_hold=HOLD[tf], max_spread_frac=v["spread_frac"], spread_mult=mult, **kw)
    return np.array([t.r for t in tr])


def one(job):
    symbol, tf = job
    s = costs_mod.settings_with_extra(Settings.load())
    try:
        df, point = frame(symbol, tf, s)
    except Exception as e:  # noqa: BLE001
        print(f"skip {symbol} {tf}: {e}", flush=True)
        return None
    cost = cost_kwargs(df, symbol, costs_mod.load())
    sig, stop = smc_signals(df)
    sig, stop = sig.to_numpy().copy(), stop.to_numpy().copy()
    sig[:250] = 0
    n = len(df)
    edges = [int(n * k / N_WINDOWS) for k in range(N_WINDOWS + 1)]
    oos, stress, gross, folds = [], [], [], []
    for k in range(TUNE_WINDOWS, N_WINDOWS):
        best, bv = None, None
        for v in VARIANTS:
            r = run(df, point, sig, stop, v, tf, cost, edges[k - TUNE_WINDOWS], edges[k])
            if len(r) >= 30 and (best is None or r.mean() > best):
                best, bv = float(r.mean()), v
        if bv is None:
            bv = {"rr": 2.0, "spread_frac": 1.0, "session": "all"}
            r = run(df, point, sig, stop, bv, tf, cost, edges[k - TUNE_WINDOWS], edges[k])
            best = float(r.mean()) if len(r) else 0.0
        r = run(df, point, sig, stop, bv, tf, cost, edges[k], edges[k + 1])
        oos.append(r)
        stress.append(run(df, point, sig, stop, bv, tf, cost, edges[k], edges[k + 1], 1.5))
        gross.append(run(df, point, sig, stop, bv, tf, cost, edges[k], edges[k + 1], 0.0))
        folds.append({"from": f"{df['time'].iloc[edges[k]]:%Y-%m-%d}", "to": f"{df['time'].iloc[edges[k + 1] - 1]:%Y-%m-%d}",
                      "picked": f"{bv['rr']:g}R, spread {'off' if bv['spread_frac'] == 1 else bv['spread_frac']}, {bv['session']}",
                      "params": bv, "tune_avg_r": round(best, 3), "trades": int(len(r)),
                      "avg_r": round(float(r.mean()) if len(r) else 0.0, 3)})
    row = summarize("smc_zone", symbol, tf, np.concatenate(oos), np.concatenate(stress), np.concatenate(gross), folds)
    # fixed default (TP 2R, no filters, all hours) over the whole test period, no tuning at all
    fixed = run(df, point, sig, stop, {"rr": 2.0, "spread_frac": 1.0, "session": "all"}, tf, cost, edges[TUNE_WINDOWS], n)
    row["fixed_2r_trades"], row["fixed_2r_avg_r"] = int(len(fixed)), round(float(fixed.mean()), 3) if len(fixed) else 0.0
    row["setups_per_day"] = round(int((sig != 0).sum()) / max(1, df["time"].dt.date.nunique()), 1)
    print(f"{symbol:9s} {tf:3s} {row['oos_trades']:5d} tr avg {row['avg_r']:+.3f} CI {row['ci_low']} {row['ci_high']} "
          f"win% {row['win_pct']} gross {row['gross_avg_r']:+.3f} {row['windows_positive']}{'  PASS' if row['pass'] else ''}", flush=True)
    return row


if __name__ == "__main__":
    t0 = time.time()
    jobs = [(sym, tf) for sym in SYMBOLS for tf in ("M1", "M5", "M15")]
    with Pool(6) as p:
        rows = [r for r in p.map(one, jobs, chunksize=1) if r]
    keys = list(rows[0].keys())
    with open(os.path.join(REPORTS_DIR, "smc_test.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    print(f"done in {(time.time() - t0) / 60:.1f} min, {len(rows)} rows, pass {sum(r['pass'] for r in rows)}")
