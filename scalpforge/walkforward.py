"""
Walk-forward test of every strategy on every symbol, with full costs.

    python -m scalpforge.walkforward [--refresh] [--symbols EURUSD,XAUUSD]   # places NO orders

Each symbol/timeframe history is cut into 6 equal time windows. For windows
3 to 6 in turn: pick the best variant (stop, reward:risk, spread filter,
session) on the two windows just before it, then trade that pick, untouched, on
that window. The four untouched windows are joined into one out-of-sample record.

Costs: real spread (candle spread x measured factor), slippage on market fills,
swap at rollovers, no commission (reports/cost_model.json, scalpforge.costs).

PASS needs all of:
- 100+ out-of-sample trades
- average R > 0 with the 95% confidence interval above zero
- positive in at least 3 of the 4 windows
- still positive with spreads 1.5x wider
STRONG = PASS and average R >= +0.15 (the gate suggested in the outside review).

Output: reports/walkforward.md and reports/walkforward.csv
"""

import argparse
import csv
import json
import math
import os
import time
from datetime import datetime, timezone

import numpy as np

from . import backtest as bt
from . import costs as costs_mod
from . import mt5_link
from .config import REPORTS_DIR, Settings
from .research import DEFAULT, MAX_HOLD, MIN_TUNE_TRADES, TFS, WARMUP, cost_kwargs, label, load, variants
from .strategies import STRATEGIES, signals

N_WINDOWS = 6
TUNE_WINDOWS = 2
SYMBOLS = costs_mod.MAIN + list(costs_mod.EXTRA)


def trades_r(df, point, strategy, v, tf, cost, spread_mult=1.0, first_signal=0):
    sig = signals(df, strategy, v["sl_atr"], v["rr"], v["session"])
    kw = {} if spread_mult == 0 else dict(cost)
    if "roll" in kw:
        kw["roll"] = df["roll"].to_numpy(float)
    tr = bt.run(df, sig, point, max_hold=MAX_HOLD[tf], max_spread_frac=v["spread_frac"],
                spread_mult=spread_mult, first_signal=first_signal, **kw)
    return np.array([t.r for t in tr])


def _avg(r):
    return float(r.mean()) if len(r) else 0.0


def walk(df, point, strategy, tf, cost):
    """Returns the joined out-of-sample record and per-window details."""
    n = len(df)
    edges = [int(n * k / N_WINDOWS) for k in range(N_WINDOWS + 1)]
    oos, stress, gross, folds = [], [], [], []
    for k in range(TUNE_WINDOWS, N_WINDOWS):
        tune = df.iloc[edges[k - TUNE_WINDOWS]:edges[k]].reset_index(drop=True)
        test = df.iloc[max(0, edges[k] - WARMUP):edges[k + 1]].reset_index(drop=True)
        first = edges[k] - max(0, edges[k] - WARMUP)
        best, best_v = None, None
        for v in variants(strategy):
            r = trades_r(tune, point, strategy, v, tf, cost)
            if len(r) >= MIN_TUNE_TRADES and (best is None or _avg(r) > best):
                best, best_v = _avg(r), v
        if best_v is None:
            best_v = dict(DEFAULT)
            best = _avg(trades_r(tune, point, strategy, best_v, tf, cost))
        r = trades_r(test, point, strategy, best_v, tf, cost, first_signal=first)
        oos.append(r)
        stress.append(trades_r(test, point, strategy, best_v, tf, cost, spread_mult=1.5, first_signal=first))
        gross.append(trades_r(test, point, strategy, best_v, tf, cost, spread_mult=0.0, first_signal=first))
        folds.append({"from": f"{df['time'].iloc[edges[k]]:%Y-%m-%d}", "to": f"{df['time'].iloc[edges[k + 1] - 1]:%Y-%m-%d}",
                      "picked": label(best_v), "params": best_v, "tune_avg_r": round(best, 3),
                      "trades": int(len(r)), "avg_r": round(_avg(r), 3)})
    allr = np.concatenate(oos) if oos else np.array([])
    return allr, np.concatenate(stress), np.concatenate(gross), folds


def summarize(strategy, symbol, tf, allr, stress, gross, folds):
    n = len(allr)
    avg = _avg(allr)
    sd = float(allr.std(ddof=1)) if n > 1 else 0.0
    se = sd / math.sqrt(n) if n > 1 else float("inf")
    lo, hi = avg - 1.96 * se, avg + 1.96 * se
    pos = sum(1 for f in folds if f["trades"] > 0 and f["avg_r"] > 0)
    ins = float(np.mean([f["tune_avg_r"] for f in folds])) if folds else 0.0
    passed = n >= 100 and lo > 0 and pos >= 3 and _avg(stress) > 0
    return {"strategy": strategy, "symbol": symbol, "tf": tf, "oos_trades": n,
            "win_pct": round(float((allr > 0).mean() * 100), 1) if n else 0.0,
            "avg_r": round(avg, 3), "ci_low": round(lo, 3) if n > 1 else None, "ci_high": round(hi, 3) if n > 1 else None,
            "t": round(avg / se, 2) if n > 1 and se > 0 else 0.0, "total_r": round(float(allr.sum()), 1),
            "windows_positive": f"{pos}/{len(folds)}", "in_sample_avg_r": round(ins, 3),
            "stress_avg_r": round(_avg(stress), 3), "gross_avg_r": round(_avg(gross), 3),
            "window_avg_r": " / ".join(f"{f['avg_r']:+.2f} ({f['trades']})" for f in folds),
            "latest_pick": folds[-1]["picked"] if folds else "", "latest_params": json.dumps(folds[-1]["params"]) if folds else "",
            "period": f"{folds[0]['from']} to {folds[-1]['to']}" if folds else "",
            "pass": passed, "strong": passed and avg >= 0.15}


def write(rows, secs, note=""):
    os.makedirs(REPORTS_DIR, exist_ok=True)
    keys = list(rows[0].keys())
    with open(os.path.join(REPORTS_DIR, "walkforward.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)
    rows = sorted(rows, key=lambda r: -r["avg_r"])
    ok = [r for r in rows if r["pass"]]
    big = [r for r in rows if r["oos_trades"] >= 100]
    pos = [r for r in big if r["avg_r"] > 0]
    allr = sum(r["total_r"] for r in rows)
    allt = sum(r["oos_trades"] for r in rows)
    L = ["# ScalpForge walk-forward test (full costs)", "",
         f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC in {secs / 60:.1f} min by "
         "`python -m scalpforge.walkforward`. No orders were placed.", "",
         f"Method: each history is cut into {N_WINDOWS} equal time windows; for windows 3-6 the variant is picked on "
         f"the {TUNE_WINDOWS} windows before and traded untouched on that window. Costs: real spread (candle spread x "
         "measured factor), slippage on market fills, swap at rollovers, no commission (`cost_model.json`). Candle times "
         "are UTC, summer time included. Warm-up candles of each test window are used for indicators only.", "",
         "**PASS** = 100+ out-of-sample trades, 95% confidence interval above zero, positive in 3 of 4 windows, and "
         "still positive at 1.5x spread. **STRONG** = PASS and +0.15R per trade or more.", "",
         f"{len(rows)} strategy/symbol/timeframe combinations were tested, so about {len(rows) // 40} would show a "
         "confidence interval above zero by luck alone.", "", "## Summary", "",
         f"- PASS: **{len(ok)}** of {len(rows)}; STRONG: **{sum(r['strong'] for r in rows)}**",
         f"- With 100+ trades: {len(big)}, of which positive: {len(pos)}",
         f"- All out-of-sample trades together: {allt} trades, {allr:+.1f}R ({allr / max(allt, 1):+.3f}R per trade)",
         ]
    if note:
        L += ["", note]
    L += ["", "## Every combination with 100+ out-of-sample trades, best first", "",
          "| Strategy | Symbol | TF | Trades | Win % | Avg R | 95% CI | Windows + | In-sample avg R | 1.5x spread | No costs | Per window | Pass |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in big:
        L.append(f"| {r['strategy']} | {r['symbol']} | {r['tf']} | {r['oos_trades']} | {r['win_pct']} | {r['avg_r']:+.3f} | "
                 f"{r['ci_low']:+.3f} to {r['ci_high']:+.3f} | {r['windows_positive']} | {r['in_sample_avg_r']:+.3f} | "
                 f"{r['stress_avg_r']:+.3f} | {r['gross_avg_r']:+.3f} | {r['window_avg_r']} | "
                 f"{'STRONG' if r['strong'] else 'PASS' if r['pass'] else ''} |")
    with open(os.path.join(REPORTS_DIR, "walkforward.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def _one(job):
    """Worker: every strategy on one symbol/timeframe, from the candle cache."""
    symbol, tf = job
    s = costs_mod.settings_with_extra(Settings.load())
    try:
        df, point = load(symbol, tf, s, False)
    except Exception as e:  # noqa: BLE001
        print(f"skip {symbol} {tf}: {e}", flush=True)
        return []
    cost = cost_kwargs(df, symbol, costs_mod.load())
    out = []
    for strategy in STRATEGIES:
        allr, st, gr, folds = walk(df, point, strategy, tf, cost)
        row = summarize(strategy, symbol, tf, allr, st, gr, folds)
        out.append(row)
        print(f"{symbol} {tf} {strategy:15s} {row['oos_trades']:5d} tr  avg {row['avg_r']:+.3f}  "
              f"CI {row['ci_low']} {row['ci_high']}  win {row['windows_positive']}  stress {row['stress_avg_r']:+.3f}"
              f"{'  PASS' if row['pass'] else ''}", flush=True)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="download candles again from MT5 first")
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    ap.add_argument("--workers", type=int, default=max(1, min(6, (os.cpu_count() or 2) // 2)))
    args = ap.parse_args()
    s = costs_mod.settings_with_extra(Settings.load())
    mt5_link.configure(s)
    t0 = time.time()
    jobs = [(sym, tf) for sym in [x.strip().upper() for x in args.symbols.split(",") if x.strip()] for tf in TFS]
    if args.refresh:                                   # MT5 calls stay in this process, one at a time
        for sym, tf in jobs:
            try:
                load(sym, tf, s, True)
                print(f"downloaded {sym} {tf}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"skip download {sym} {tf}: {e}", flush=True)
            time.sleep(1)
    from multiprocessing import Pool
    with Pool(args.workers) as pool:
        rows = [r for part in pool.map(_one, jobs, chunksize=1) for r in part]
    write(rows, time.time() - t0)


if __name__ == "__main__":
    main()
