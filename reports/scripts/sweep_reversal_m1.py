import sys
sys.path.insert(0, r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge")
import numpy as np, pandas as pd
from scalpforge.strategies import atr, ema, SESSIONS
ROOT = r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge\state\cache\\"
m5, pt = pd.read_pickle(ROOT + "XAUUSD_M5.pkl"); m5 = m5.reset_index(drop=True)
m1, _ = pd.read_pickle(ROOT + "XAUUSD_M1.pkl"); m1 = m1.reset_index(drop=True)
exec(open(r"C:\Users\godfr\AppData\Local\Temp\claude\s\788924583100\scratchpad\sweep.py", encoding="utf-8").read().split("GRID = list(")[0].split("def sweep_signals")[1].join(["def sweep_signals", ""]) if False else "")
def sweep_signals(df, n, rr, trend, session, buf=0.25):
    a = atr(df); h, l, c = df["high"], df["low"], df["close"]
    hi = h.rolling(n).max().shift(); lo = l.rolling(n).min().shift()
    short = (h > hi) & (c < hi); long_ = (l < lo) & (c > lo)
    if trend == "with":
        e = ema(c, 200); short &= c < e; long_ &= c > e
    s = long_.astype(int) - short.astype(int)
    hrs = df["time"].dt.hour; a0, b0 = SESSIONS[session]; s = s.where((hrs >= a0) & (hrs < b0), 0); s.iloc[:210] = 0
    sl = np.maximum(np.where(s < 0, h - c, c - l) + buf * a, 0.5 * a)
    return pd.DataFrame({"signal": s, "sl": sl, "tp": rr * sl})
o1, h1, l1, c1 = (m1[k].to_numpy(float) for k in ("open", "high", "low", "close")); sp1 = m1["spread"].to_numpy(float) * pt
k5 = np.searchsorted(m5["time"].to_numpy(), m1["time"].to_numpy(), side="right") - 1
first5 = {}
for j, kk in enumerate(k5): first5.setdefault(kk, j)
def run(g):
    sig = sweep_signals(m5, *g); out = []; busy = -1
    for i in np.flatnonzero(sig["signal"].to_numpy() != 0):
        j = first5.get(i + 1)
        if j is None or j <= busy: continue
        side = int(sig["signal"].iat[i]); sld = sig["sl"].iat[i]; tpd = sig["tp"].iat[i]
        if m5["spread"].iat[i] * pt > 0.2 * sld: continue
        entry = o1[j] + sp1[j] if side == 1 else o1[j]; stop = entry - side * sld; tgt = entry + side * tpd
        r = None
        for k in range(j, min(j + 180, len(m1))):
            hh, ll, oo = (h1[k], l1[k], o1[k]) if side == 1 else (h1[k] + sp1[k], l1[k] + sp1[k], o1[k] + sp1[k])
            if side == 1:
                if ll <= stop: r = (min(oo, stop) - entry) / sld; break
                if hh >= tgt: r = (tgt - entry) / sld; break
            else:
                if hh >= stop: r = (entry - max(oo, stop)) / sld; break
                if ll <= tgt: r = (entry - tgt) / sld; break
        if r is None:
            px = c1[k] if side == 1 else c1[k] + sp1[k]; r = (px - entry) * side / sld
        out.append(r); busy = k
    r = np.array(out); return len(r), round((r > 0).mean() * 100, 1), round(r.mean(), 3), round(r.mean() / (r.std(ddof=1) / np.sqrt(len(r))), 2)
for g in [(20, 1.5, "none", "all"), (50, 2.0, "with", "london_ny"), (10, 1.5, "with", "london_ny")]:
    print(g, run(g))
