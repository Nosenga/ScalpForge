"""Asian-range breakout on gold, trading WITH the break. Gold M5, Jul 2025-Dec 2026, full costs.
Asia range: high/low from 19:00 to 03:00 New York time (00:00-08:00 UTC in winter).
Entry window 03:00 to `until` NY. Entry 'close' = first M5 close beyond the range, enter next open (market);
'stop' = buy-stop/sell-stop order at the range edge +/- 0.1 (fills at the level or the gap open, + slippage).
One trade per day (first break). Stop: 'opp' = other side of the range, 'mid' = range middle, 'atr' = 1.5 ATR(14 M5 x 12 = 1h).
Target: 1R, 2R, 3R. Time exit 16:00 NY. Range filter (variant): only if range width is between 0.5x and 1.5x its 20-day median.
Costs: spread, 0.27 slippage on market fills (entry/stop/time exit), swap if held over a rollover (not here: time exit)."""
import itertools, sys, numpy as np, pandas as pd
sys.path.insert(0, "/mnt/project-files/research/smc_sniper")
from sniper import load, summ
SLIP = 0.27

def trades(d, entry="close", stop="opp", rr=2.0, until=11 * 60, filt=False):
    o, h, l, c, sp, m = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "sp", "m"))
    t = d.time.to_numpy(); n = len(d)
    day = d.day.to_numpy()
    asia = (m >= 19 * 60) | (m < 3 * 60)
    sess = np.where(m >= 19 * 60, day + np.timedelta64(1, "D"), day)     # evening belongs to the next day
    g = pd.DataFrame({"s": sess, "h": h, "l": l})[asia].groupby("s")
    rh, rl = g.h.max(), g.l.min(); width = rh - rl
    med = width.rolling(20, min_periods=10).median().shift()
    a1h = pd.Series(h - l).rolling(12 * 14).mean().to_numpy()
    out = []; busy = -1
    first = {}
    for i in np.flatnonzero((m >= 3 * 60) & (m < until)):
        dd = day[i]
        if dd in first or i <= busy or dd not in rh.index: continue
        H, L = rh[dd], rl[dd]; W = H - L
        if filt and not (np.isfinite(med.get(dd, np.nan)) and 0.5 * med[dd] <= W <= 1.5 * med[dd]): continue
        s = 0
        if entry == "close":
            if c[i] > H: s = 1
            elif c[i] < L: s = -1
            if s == 0 or i + 1 >= n: continue
            j = i + 1; e = (o[j] + sp[j] + SLIP) if s == 1 else (o[j] - SLIP)
        else:
            ask_hi = h[i] + sp[i]
            if ask_hi >= H + 0.1: s = 1
            elif l[i] <= L - 0.1: s = -1
            if s == 0: continue
            j = i
            lvl = H + 0.1 if s == 1 else L - 0.1
            op = o[i] + sp[i] if s == 1 else o[i]
            e = (max(lvl, op) + SLIP) if s == 1 else (min(lvl, op) - SLIP)
        first[dd] = True
        sd = {"opp": (e - L) if s == 1 else (H - e), "mid": (e - (H + L) / 2) * s, "atr": 1.5 * a1h[i] * 12 / 12}[stop]
        if not sd > 0: continue
        stp = e - s * sd; tgt = e + s * rr * sd; res = None
        for k in range(j, n):
            hi, lo = (h[k], l[k]) if s == 1 else (h[k] + sp[k], l[k] + sp[k])
            op = o[k] if s == 1 else o[k] + sp[k]
            hsl = lo <= stp if s == 1 else hi >= stp; htp = hi >= tgt if s == 1 else lo <= tgt
            if k == j and entry == "stop": htp = htp and (c[k] - e) * s > 0     # same-bar target only if the bar closed in profit
            bull = c[k] >= o[k]
            fill = (min(stp, op) if s == 1 else max(stp, op)) - s * SLIP
            if hsl and htp: res = (fill - e) * s if (bull if s == 1 else not bull) else rr * sd
            elif hsl: res = (fill - e) * s
            elif htp: res = rr * sd
            elif m[k] >= 16 * 60 or day[k] != dd:
                px = (c[k] if s == 1 else c[k] + sp[k]) - s * SLIP; res = (px - e) * s
            if res is not None: break
        if res is None: break
        out.append(dict(time=t[j], side=s, R=res / sd, usd=res, risk=sd)); busy = k
    return pd.DataFrame(out)

d = load("M5")
V = list(itertools.product(("close", "stop"), ("opp", "mid", "atr"), (1.0, 2.0, 3.0), (11 * 60, 14 * 60), (False, True)))
res = {}; rows = []
for v in V:
    r = trades(d, *v); res[v] = r
    rows.append(dict(variant=f"entry {v[0]}, stop {v[1]}, {v[2]:g}R, entries until {v[3]//60}:00 NY, range filter {v[4]}", **summ(r)))
df = pd.DataFrame(rows).sort_values("avgR", ascending=False); df.to_csv("asia_break_variants.csv", index=False)
edges = pd.date_range(d.time.iloc[0], d.time.iloc[-1], periods=7)
wf, picks = [], []
for k in range(1, 6):
    best, bv = -9, None
    for v, r in res.items():
        p = r[r.time < edges[k]] if len(r) else r
        if len(p) >= 20 and p.R.mean() > best: best, bv = p.R.mean(), v
    cur = res[bv][(res[bv].time >= edges[k]) & (res[bv].time < edges[k + 1])]
    wf.append(cur); picks.append((str(edges[k].date()), bv, round(best, 3), summ(cur)))
pd.set_option("display.width", 220)
print(df.head(8).to_string(index=False)); print(df.tail(3).to_string(index=False))
print("variants positive:", (df.avgR > 0).sum(), "/", len(df), " mean avgR", round(df.avgR.mean(), 3))
for p in picks: print(p)
print("WALK-FORWARD:", summ(pd.concat(wf)))
top = df.iloc[0].variant; v = V[[f"entry {x[0]}, stop {x[1]}, {x[2]:g}R, entries until {x[3]//60}:00 NY, range filter {x[4]}" for x in V].index(top)]
r = res[v]; print("best per window R:", [round(r[(r.time >= edges[k]) & (r.time < edges[k + 1])].R.sum(), 1) for k in range(6)])
