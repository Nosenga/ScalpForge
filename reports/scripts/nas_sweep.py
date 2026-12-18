"""
NAS100 New York session liquidity sweep, walk-forward with full costs.

Idea (from the Gemini write-up): in the New York open (09:30-11:00 New York time)
or Power Hour (14:00-16:00), price spikes past the previous day's high/low or the
pre-market (04:00-09:30) high/low, then structure shifts back: a candle closes
back inside the level AND beyond the extreme of the few candles before the spike.
Enter the other way at the next open. Stop just beyond the spike's extreme
(+0.1 ATR), target a multiple of the stop. One trade per side per day.

Run from the ScalpForge folder:  .venv\\Scripts\\python.exe reports\\scripts\\nas_sweep.py
Places no orders. Uses the candle cache (state/cache) and reports/cost_model.json.
"""
import itertools
import json
import math
import os
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from scalpforge import backtest as bt  # noqa: E402
from scalpforge import costs as costs_mod  # noqa: E402
from scalpforge.config import REPORTS_DIR, Settings  # noqa: E402
from scalpforge.research import MAX_HOLD, cost_kwargs, load  # noqa: E402
from scalpforge.strategies import atr  # noqa: E402
from scalpforge.walkforward import N_WINDOWS, TUNE_WINDOWS, summarize  # noqa: E402

NY = ZoneInfo("America/New_York")
GRID = {"levels": ["pdhl", "pre", "both"], "window": ["open", "power", "both"], "rr": [1.0, 1.5, 2.0, 3.0],
        "lookback": [3, 5]}
WINDOWS = {"open": [(9 * 60 + 30, 11 * 60)], "power": [(14 * 60, 16 * 60)],
           "both": [(9 * 60 + 30, 11 * 60), (14 * 60, 16 * 60)]}
MAX_WAIT = {"M1": 15, "M5": 6}        # candles allowed between the spike and the structure shift


def prep(df):
    ny = df["time"].dt.tz_localize("UTC").dt.tz_convert(NY)
    d = pd.DataFrame({"mins": (ny.dt.hour * 60 + ny.dt.minute).to_numpy(),
                      "date": ny.dt.tz_localize(None).dt.normalize().to_numpy()})
    bday = (ny + pd.Timedelta(hours=7)).dt.tz_localize(None).dt.normalize()     # broker day: 17:00 NY to 17:00 NY
    dh = df.groupby(bday.to_numpy())["high"].max()
    dl = df.groupby(bday.to_numpy())["low"].min()
    days = dh.index
    prev = {days[i]: (dh.iloc[i - 1], dl.iloc[i - 1]) for i in range(1, len(days))}
    d["pdh"] = [prev.get(b, (np.nan, np.nan))[0] for b in bday]
    d["pdl"] = [prev.get(b, (np.nan, np.nan))[1] for b in bday]
    pre = (d["mins"] >= 4 * 60) & (d["mins"] < 9 * 60 + 30)
    ph = df["high"].where(pre).groupby(d["date"]).transform("max")
    pl = df["low"].where(pre).groupby(d["date"]).transform("min")
    d["preh"], d["prel"] = ph.to_numpy(), pl.to_numpy()
    d["atr"] = atr(df).to_numpy()
    return d


def sweep_signals(df, d, v, tf):
    n = len(df)
    h, l, c = df["high"].to_numpy(), df["low"].to_numpy(), df["close"].to_numpy()
    mins, date = d["mins"].to_numpy(), d["date"].to_numpy()
    inwin = np.zeros(n, bool)
    for a, b in WINDOWS[v["window"]]:
        inwin |= (mins >= a) & (mins < b)
    ups, dns = [], []
    if v["levels"] in ("pdhl", "both"):
        ups.append(d["pdh"].to_numpy()); dns.append(d["pdl"].to_numpy())
    if v["levels"] in ("pre", "both"):
        ups.append(d["preh"].to_numpy()); dns.append(d["prel"].to_numpy())
    sig = np.zeros(n, int)
    sl = np.full(n, np.nan)
    a = d["atr"].to_numpy()
    lb, wait = v["lookback"], MAX_WAIT[tf]
    done = set()
    for i in np.flatnonzero(inwin):
        if i < lb + 1 or not np.isfinite(a[i]):
            continue
        for lv_list, side in ((ups, -1), (dns, 1)):
            if (date[i], side) in done:
                continue
            for lv in lv_list:
                L = lv[i]
                if not np.isfinite(L):
                    continue
                if side == -1 and h[i] > L and h[i - 1] <= L:          # spike above a high
                    ref = l[i - lb:i].min()
                    for k in range(i, min(n - 1, i + wait)):
                        if not inwin[k] or date[k] != date[i]:
                            break
                        if c[k] < L and c[k] < ref:                     # back inside and structure broken
                            ext = h[i:k + 1].max() + 0.1 * a[k]
                            sig[k], sl[k] = -1, ext - c[k]
                            done.add((date[i], side))
                            break
                elif side == 1 and l[i] < L and l[i - 1] >= L:          # spike below a low
                    ref = h[i - lb:i].max()
                    for k in range(i, min(n - 1, i + wait)):
                        if not inwin[k] or date[k] != date[i]:
                            break
                        if c[k] > L and c[k] > ref:
                            ext = l[i:k + 1].min() - 0.1 * a[k]
                            sig[k], sl[k] = 1, c[k] - ext
                            done.add((date[i], side))
                            break
                if (date[i], side) in done:
                    break
    sl = np.where(sl > 0, sl, np.nan)
    return pd.DataFrame({"signal": np.where(np.isfinite(sl), sig, 0), "sl": sl, "tp": v["rr"] * sl})


def trades_r(df, d, point, v, tf, cost, spread_mult=1.0, first=0):
    sig = sweep_signals(df, d, v, tf)
    kw = {} if spread_mult == 0 else dict(cost)
    if "roll" in kw:
        kw["roll"] = df["roll"].to_numpy(float)
    return np.array([t.r for t in bt.run(df, sig, point, max_hold=MAX_HOLD[tf], spread_mult=spread_mult,
                                         first_signal=first, **kw)])


def main():
    s = costs_mod.settings_with_extra(Settings.load())
    cm = costs_mod.load()
    variants = [dict(zip(GRID, x)) for x in itertools.product(*GRID.values())]
    rows = []
    for symbol in ["USA100", "US100.F", "USA30", "USA500"]:
        for tf in ["M1", "M5"]:
            df, point = load(symbol, tf, s, False)
            cost = cost_kwargs(df, symbol, cm)
            d = prep(df)
            n = len(df)
            edges = [int(n * k / N_WINDOWS) for k in range(N_WINDOWS + 1)]
            oos, st, gr, folds = [], [], [], []
            for k in range(TUNE_WINDOWS, N_WINDOWS):
                a0, a1, b0, b1 = edges[k - TUNE_WINDOWS], edges[k], max(0, edges[k] - 300), edges[k + 1]
                tune, dt = df.iloc[a0:a1].reset_index(drop=True), d.iloc[a0:a1].reset_index(drop=True)
                test, dte = df.iloc[b0:b1].reset_index(drop=True), d.iloc[b0:b1].reset_index(drop=True)
                best, bv = None, None
                for v in variants:
                    r = trades_r(tune, dt, point, v, tf, cost)
                    if len(r) >= 20 and (best is None or r.mean() > best):
                        best, bv = float(r.mean()), v
                if bv is None:
                    bv, best = variants[0], 0.0
                first = edges[k] - b0
                r = trades_r(test, dte, point, bv, tf, cost, first=first)
                oos.append(r)
                st.append(trades_r(test, dte, point, bv, tf, cost, 1.5, first))
                gr.append(trades_r(test, dte, point, bv, tf, cost, 0.0, first))
                folds.append({"from": f"{df.time.iloc[edges[k]]:%Y-%m-%d}", "to": f"{df.time.iloc[b1 - 1]:%Y-%m-%d}",
                              "picked": json.dumps(bv), "params": bv, "tune_avg_r": round(best, 3),
                              "trades": int(len(r)), "avg_r": round(float(r.mean()) if len(r) else 0.0, 3)})
            row = summarize("ny_sweep", symbol, tf, np.concatenate(oos), np.concatenate(st), np.concatenate(gr), folds)
            rows.append(row)
            print(symbol, tf, row["oos_trades"], row["win_pct"], row["avg_r"], row["ci_low"], row["ci_high"],
                  row["windows_positive"], row["stress_avg_r"], row["gross_avg_r"], row["window_avg_r"],
                  "PASS" if row["pass"] else "", flush=True)
    pd.DataFrame(rows).to_csv(os.path.join(REPORTS_DIR, "nas_sweep.csv"), index=False)


if __name__ == "__main__":
    main()
