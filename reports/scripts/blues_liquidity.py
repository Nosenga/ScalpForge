"""Blues Chaser 'toward liquidity' variant.
Liquidity pools (all only known once confirmed, no look-ahead):
  - swing highs/lows: pivot with `w` lower highs (higher lows) on each side, confirmed w bars later
  - equal highs/lows: two unswept swing points within 0.1 x ATR of each other (stronger pool)
  - previous day high/low (broker day)
A pool is removed once price trades through it (swept).
At each bar: nearest unswept pool above and below the close. Trade toward the nearer one if it is within
`max_atr` x ATR (closer = more likely to be reached). TP = pool level + buffer (just through it = the sweep).
SL = sl_mult x the distance to the pool, on the other side."""
import numpy as np, pandas as pd
from blues_lab import load, atr, stats

def pools(d, w=5, lookback=2000, use=("swing", "equal", "pdh")):
    h, l, c = d.high.to_numpy(), d.low.to_numpy(), d.close.to_numpy(); n = len(d)
    A = atr(d); day = d.time.dt.date.to_numpy()
    above = np.full(n, np.nan); below = np.full(n, np.nan); kind_up = np.empty(n, object); kind_dn = np.empty(n, object)
    highs, lows = [], []      # [level, bar, kind]
    pdh = pdl = None; dh = dl = None; cur = None
    for i in range(n):
        if day[i] != cur:      # new day: yesterday's high/low become pools
            if cur is not None and "pdh" in use:
                highs.append([dh, i, "PDH"]); lows.append([dl, i, "PDL"])
            cur = day[i]; dh, dl = h[i], l[i]
        dh = max(dh, h[i]); dl = min(dl, l[i])
        j = i - w             # pivot at j confirmed now
        if j >= w and "swing" in use:
            if h[j] == h[j - w:i + 1].max():
                k = "SWING"
                if "equal" in use and any(abs(x[0] - h[j]) <= .1 * A[i] for x in highs if x[2] != "PDH"): k = "EQH"
                highs.append([h[j], i, k])
            if l[j] == l[j - w:i + 1].min():
                k = "SWING"
                if "equal" in use and any(abs(x[0] - l[j]) <= .1 * A[i] for x in lows if x[2] != "PDL"): k = "EQL"
                lows.append([l[j], i, k])
        # sweep: price traded through
        highs = [x for x in highs if h[i] <= x[0] and i - x[1] < lookback]
        lows = [x for x in lows if l[i] >= x[0] and i - x[1] < lookback]
        if highs:
            x = min(highs, key=lambda x: x[0]); above[i] = x[0]; kind_up[i] = x[2]
        if lows:
            x = max(lows, key=lambda x: x[0]); below[i] = x[0]; kind_dn[i] = x[2]
    return above, below, kind_up, kind_dn, A

def plan(d, P, max_atr=1.0, min_atr=0.1, only=None):
    """Per bar: side toward the nearer pool, and the distance to it."""
    above, below, ku, kd, A = P; c = d.close.to_numpy()
    du = above - c; dd = c - below
    side = np.zeros(len(d), int); dist = np.full(len(d), np.nan); kind = np.empty(len(d), object)
    up = (du < dd) | np.isnan(dd); up &= ~np.isnan(du)
    dn = ~up & ~np.isnan(dd)
    side[up] = 1; dist[up] = du[up]; kind[up] = ku[up]
    side[dn] = -1; dist[dn] = dd[dn]; kind[dn] = kd[dn]
    ok = (dist <= max_atr * A) & (dist >= min_atr * A)
    if only: ok &= np.isin(kind, only)
    side[~ok] = 0
    return side, dist

def run_plan(d, side, dist, start, end, sl_mult=1.0, buffer=0.0, fixed=None):
    """fixed=(tp,sl): Blues-style fixed target/stop but direction toward the pool. Else TP at the pool."""
    o, h, l, c, sp = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "sp"))
    out = []; j = max(start, 300); hit_pool = []
    while j < end:
        s = side[j - 1]
        if s == 0: j += 1; continue
        e = o[j] + sp[j] if s == 1 else o[j]
        if fixed: T, S = fixed
        else:
            pool = c[j - 1] + s * dist[j - 1]
            T = (pool - e) * s + buffer          # to just through the pool, from the actual fill
            S = sl_mult * dist[j - 1]
            if T <= 0: j += 1; continue
        tgt = e + s * T; stop = e - s * S; res = None
        for k in range(j, end):
            hi, lo = (h[k], l[k]) if s == 1 else (h[k] + sp[k], l[k] + sp[k])
            op = o[k] if s == 1 else o[k] + sp[k]
            fill = min(stop, op) if s == 1 else max(stop, op)
            hsl = lo <= stop if s == 1 else hi >= stop
            htp = hi >= tgt if s == 1 else lo <= tgt
            bull = c[k] >= o[k]
            if hsl and htp: res = (fill - e) * s if (bull if s == 1 else not bull) else T
            elif hsl: res = (fill - e) * s
            elif htp: res = T
            if res is not None: break
        if res is None: break
        out.append(res); j = k + 1
    return np.array(out)

def reach_rate(d, side, dist, start, end, horizon=500):
    """Without spread: how often price touches the pool before moving the same distance the other way."""
    h, l, c = d.high.to_numpy(), d.low.to_numpy(), d.close.to_numpy(); r = []
    for j in range(max(start, 300), end, 7):
        s = side[j - 1]
        if s == 0: continue
        p0 = c[j - 1]; tgt = p0 + s * dist[j - 1]; bad = p0 - s * dist[j - 1]
        for k in range(j, min(end, j + horizon)):
            up = h[k] >= (tgt if s == 1 else bad); dn = l[k] <= (bad if s == 1 else tgt)
            if up or dn:
                if up and dn: break
                r.append(1 if (up if s == 1 else dn) else 0); break
    return np.mean(r) if r else np.nan, len(r)
