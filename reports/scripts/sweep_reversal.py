import sys, itertools, json
sys.path.insert(0, r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge")
import numpy as np, pandas as pd
from scalpforge import backtest as bt
from scalpforge.strategies import atr, ema, SESSIONS

ROOT = r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge\state\cache\\"
m5, pt = pd.read_pickle(ROOT + "XAUUSD_M5.pkl"); m5 = m5.reset_index(drop=True)
m15 = (m5.set_index("time").resample("15min", label="left", closed="left")
       .agg({"open": "first", "high": "max", "low": "min", "close": "last", "volume": "sum", "spread": "max"})
       .dropna().reset_index())

def sweep_signals(df, n, rr, trend, session, buf=0.25):
    a = atr(df); h, l, c = df["high"], df["low"], df["close"]
    hi = h.rolling(n).max().shift(); lo = l.rolling(n).min().shift()
    short = (h > hi) & (c < hi)           # poked above the recent high, closed back below it
    long_ = (l < lo) & (c > lo)
    if trend == "with":                   # only fade against the poke when the bigger trend agrees
        e = ema(c, 200); short &= c < e; long_ &= c > e
    s = long_.astype(int) - short.astype(int)
    hrs = df["time"].dt.hour; a0, b0 = SESSIONS[session]
    s = s.where((hrs >= a0) & (hrs < b0), 0)
    s.iloc[:210] = 0
    sl = np.where(s < 0, h - c, c - l) + buf * a     # beyond the sweep's extreme
    sl = np.maximum(sl, 0.5 * a)
    return pd.DataFrame({"signal": s, "sl": sl, "tp": rr * sl})

def main():
  pass
GRID = list(itertools.product([10, 20, 50], [1.0, 1.5, 2.0], ["none", "with"], ["all", "london_ny"]))
DEFAULT = (20, 1.5, "none", "all")
HOLD = {"M5": 36, "M15": 16}
out = {}
for tf, df in (("M5", m5), ("M15", m15)):
    cut = int(len(df) * 0.7)
    parts = {"tune": df.iloc[:cut].reset_index(drop=True), "test": df.iloc[cut:].reset_index(drop=True)}
    rows = []
    for g in GRID:
        r = {"n": g[0], "rr": g[1], "trend": g[2], "session": g[3]}
        for nm, d in parts.items():
            for mult in (1.0, 1.5):
                st = bt.stats(bt.run(d, sweep_signals(d, *g), pt, max_hold=HOLD[tf], max_spread_frac=0.2, spread_mult=mult))
                key = nm if mult == 1.0 else nm + "_stress"
                r[key] = st
        rows.append(r)
    ok = [r for r in rows if r["tune"]["trades"] >= 100]
    best = max(ok, key=lambda r: r["tune"]["avg_r"])
    dflt = next(r for r in rows if (r["n"], r["rr"], r["trend"], r["session"]) == DEFAULT)
    pos_test = sum(r["test"]["avg_r"] > 0 for r in rows)
    out[tf] = {"tune_period": f"{parts['tune'].time.iloc[0]:%Y-%m-%d} to {parts['tune'].time.iloc[-1]:%Y-%m-%d}",
               "test_period": f"{parts['test'].time.iloc[0]:%Y-%m-%d} to {parts['test'].time.iloc[-1]:%Y-%m-%d}",
               "best": best, "default": dflt, "positive_on_test": f"{pos_test}/{len(rows)}",
               "top5_tune": sorted(ok, key=lambda r: -r["tune"]["avg_r"])[:5]}
    print(tf, out[tf]["tune_period"], "|", out[tf]["test_period"], "| positive on test:", out[tf]["positive_on_test"])
    for lab, r in (("PICKED", best), ("DEFAULT", dflt)):
        print(f"  {lab}: N{r['n']} RR{r['rr']} trend={r['trend']} {r['session']}")
        for k in ("tune", "test", "test_stress"):
            s = r[k]; print(f"    {k:11} n={s['trades']} win={s['win_pct']} avg={s['avg_r']} t={s['t']} tot={s['total_r']}")
    print("  top5 on tune -> test:", [(r['n'], r['rr'], r['trend'], r['session'], r['tune']['avg_r'], r['test']['avg_r'], r['test']['trades']) for r in out[tf]['top5_tune']])
json.dump(out, open(sys.argv[1], "w"), indent=1, default=str)
