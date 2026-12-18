import sys, csv, json
sys.path.insert(0, r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge")
import numpy as np, pandas as pd
from scalpforge.strategies import signals, STRATEGIES

ROOT = r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge"
P = {}
with open(ROOT + r"\reports\backtest.csv", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["tf"] == "M5":
            P[(r["strategy"], r["symbol"])] = json.loads(r["params"])
RULES = ["base", "be_1R", "be_0.5R", "trail_1R", "cut_-0.5R_close", "stale_30min"]
HOLD = 180

def sim_trade(j, side, entry, sld, tpd, rule, o1, h1, l1, c1, sp1, n):
    stop = entry - side * sld; tgt = entry + side * tpd; best = 0.0
    for k in range(j, min(j + HOLD, n)):
        sp = sp1[k]
        if side == 1: oo, hh, ll, cc = o1[k], h1[k], l1[k], c1[k]
        else: oo, hh, ll, cc = o1[k] + sp, h1[k] + sp, l1[k] + sp, c1[k] + sp
        # stop first (pessimistic), gap fills at the open
        if side == 1 and ll <= stop: return (min(oo, stop) - entry) / sld if k > j else (stop - entry) / sld
        if side == -1 and hh >= stop: return (entry - max(oo, stop)) / sld if k > j else (entry - stop) / sld
        if side == 1 and hh >= tgt: return (tgt - entry) / sld
        if side == -1 and ll <= tgt: return (entry - tgt) / sld
        fav = ((hh - entry) if side == 1 else (entry - ll)) / sld
        now = (cc - entry) * side / sld
        best = max(best, fav)
        if rule == "cut_-0.5R_close" and now <= -0.5: return now
        if rule == "stale_30min" and k - j >= 30 and now < 0: return now
        if rule == "be_1R" and best >= 1.0: stop = entry if side == 1 else entry; stop = max(stop, entry) if side == 1 else min(stop, entry)
        if rule == "be_0.5R" and best >= 0.5: stop = max(stop, entry) if side == 1 else min(stop, entry)
        if rule == "trail_1R" and best >= 1.0:
            ns = entry + side * (best - 1.0) * sld
            stop = max(stop, ns) if side == 1 else min(stop, ns)
    k = min(j + HOLD, n) - 1
    px = c1[k] if side == 1 else c1[k] + sp1[k]
    return (px - entry) * side / sld

rows = []
for sym in ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD"]:
    m5, pt = pd.read_pickle(ROOT + rf"\state\cache\{sym}_M5.pkl"); m1, _ = pd.read_pickle(ROOT + rf"\state\cache\{sym}_M1.pkl")
    m5 = m5.reset_index(drop=True); m1 = m1.reset_index(drop=True)
    o1, h1, l1, c1 = (m1[k].to_numpy(float) for k in ("open", "high", "low", "close")); sp1 = m1["spread"].to_numpy(float) * pt
    n = len(m1); k5 = np.searchsorted(m5["time"].to_numpy(), m1["time"].to_numpy(), side="right") - 1
    first5 = {}
    for j, kk in enumerate(k5): first5.setdefault(kk, j)
    start = m1["time"].iloc[0] + pd.Timedelta(days=2); cut = m1["time"].iloc[int(n * 0.7)]
    for strat in STRATEGIES:
        p = P.get((strat, sym))
        if not p: continue
        sig = signals(m5, strat, p["sl_atr"], p["rr"], p["session"])
        # entries are the same for every rule (one trade at a time, using the BASE exit to free the slot)
        entries = []; busy = -1
        for i in np.flatnonzero(sig["signal"].to_numpy() != 0):
            j = first5.get(i + 1)
            if j is None or j <= busy or m1["time"].iloc[j] < start: continue
            sld = sig["sl"].iat[i]
            if m5["spread"].iat[i] * pt > p["spread_frac"] * sld: continue
            side = int(sig["signal"].iat[i]); entries.append((j, side, sld, sig["tp"].iat[i])); busy = j + HOLD
        for rule in RULES:
            rr_old, rr_new = [], []
            for j, side, sld, tpd in entries:
                entry = o1[j] + sp1[j] if side == 1 else o1[j]
                r = sim_trade(j, side, entry, sld, tpd, rule, o1, h1, l1, c1, sp1, n)
                (rr_old if m1["time"].iloc[j] < cut else rr_new).append(r)
            rows.append({"symbol": sym, "strategy": strat, "rule": rule, "rr": p["rr"],
                         "n_old": len(rr_old), "avg_old": np.mean(rr_old) if rr_old else np.nan,
                         "n_new": len(rr_new), "avg_new": np.mean(rr_new) if rr_new else np.nan,
                         "n": len(rr_old) + len(rr_new), "avg": np.mean(rr_old + rr_new) if entries else np.nan,
                         "win": np.mean(np.array(rr_old + rr_new) > 0) * 100 if entries else np.nan,
                         "tot": float(np.sum(rr_old + rr_new))})
R = pd.DataFrame(rows); R.to_csv(sys.argv[1], index=False)
base = R[R.rule == "base"].set_index(["symbol", "strategy"])
pd.set_option("display.width", 200)
print("combos:", len(base), "trades:", int(base.n.sum()))
print("BASE: avg over combos (trade-weighted)", round(base.tot.sum() / base.n.sum(), 3), "| combos positive:", int((base.avg > 0).sum()))
for rule in RULES[1:]:
    x = R[R.rule == rule].set_index(["symbol", "strategy"])
    d_old = (x.avg_old - base.avg_old); d_new = (x.avg_new - base.avg_new)
    print(f"{rule:16} all-trades avg {x.tot.sum()/x.n.sum():+.3f}R (base {base.tot.sum()/base.n.sum():+.3f}) | "
          f"better in older {int((d_old>0).sum())}/{d_old.notna().sum()} combos, newer {int((d_new>0).sum())}/{d_new.notna().sum()} | "
          f"mean change older {d_old.mean():+.3f} newer {d_new.mean():+.3f} | win% {x.win.mean():.1f} vs {base.win.mean():.1f} | combos positive {int((x.avg>0).sum())}")
