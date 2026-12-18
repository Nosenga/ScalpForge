"""'SMC Sniper' backtest (another AI's plan), gold, full costs.
Session windows (New York time): London 03:00-05:00, NY 09:30-11:00.
Pools: unswept swing highs/lows (pivot w=3 each side, from the last 50 bars) + previous NY-day high/low.
Sweep: a candle's wick goes through a pool and it closes back inside.
Confirmation (variant): 'engulf' = within 3 candles a candle whose body engulfs the previous body in the fade direction
  and closes back inside; 'choch' = within 6 candles a close beyond the extreme of the 5 candles before the sweep.
Entry: next candle open (market: spread + slippage). Stop: beyond the sweep wick + 0.1 ATR (market fill + slippage).
Exits (variant): 'pool' = TP at the nearest opposing unswept pool; '3R'; 'split' = half at the pool, SL to entry, rest 3R.
Min target: first target distance >= 3 x total cost (spread + 2 x slippage). Swap per rollover held (gold long -0.7286/oz,
short 0; x3 on Wednesday). Results in R (risk = entry to stop) and in $ at 0.01 lot."""
import sys, numpy as np, pandas as pd
from zoneinfo import ZoneInfo
D = "/mnt/user-data/uploads/projects/ScalpForge/state/cache/"
SLIP, SWAP_LONG, SWAP_SHORT = 0.27, -0.7286, 0.0

def load(tf, sym="XAUUSD", minsp=34):
    d, pt = pd.read_pickle(D + f"{sym}_{tf}.pkl"); d = d.reset_index(drop=True)
    d["sp"] = d.spread.clip(lower=minsp) * pt
    ny = d.time.dt.tz_localize("UTC").dt.tz_convert(ZoneInfo("America/New_York"))
    d["m"] = ny.dt.hour * 60 + ny.dt.minute
    d["day"] = ny.dt.tz_localize(None).dt.normalize()
    d["bday"] = (ny + pd.Timedelta(hours=7)).dt.tz_localize(None).dt.normalize()   # trading day rolls at 17:00 NY
    d["dow"] = ny.dt.dayofweek
    tr = np.maximum(d.high - d.low, np.maximum(abs(d.high - d.close.shift()), abs(d.low - d.close.shift())))
    d["atr"] = tr.rolling(14).mean()
    c = d.close; d["ema_h4"] = c.ewm(span=50 * (48 if tf == "M5" else 240), adjust=False).mean()  # ~EMA50 on H4
    return d

WIN = {"london": (180, 300), "ny": (570, 660)}

def signals(d, sessions=("london", "ny"), confirm="engulf", w=3, lookback=50, trend=False):
    o, h, l, c, a = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "atr"))
    m, bday = d.m.to_numpy(), d.bday.to_numpy(); n = len(d)
    inwin = np.zeros(n, bool)
    for s in sessions: inwin |= (m >= WIN[s][0]) & (m < WIN[s][1])
    dh = d.groupby("bday").high.max(); dl = d.groupby("bday").low.min()
    pdh = d.bday.map(dict(zip(dh.index[1:], dh.values[:-1]))).to_numpy(float)
    pdl = d.bday.map(dict(zip(dl.index[1:], dl.values[:-1]))).to_numpy(float)
    ema = d.ema_h4.to_numpy()
    highs, lows = [], []    # unswept swing pools [level, bar]
    out = []                # (entry_bar, side, stop_dist, pool_target_dist_from_close, sweep_bar)
    done = set(); pending = None
    for i in range(n):
        j = i - w
        if j >= w:
            if h[j] == h[j - w:i + 1].max(): highs.append([h[j], i])
            if l[j] == l[j - w:i + 1].min(): lows.append([l[j], i])
        hp = [x for x in highs if i - x[1] <= lookback]; lp = [x for x in lows if i - x[1] <= lookback]
        if pending is not None:     # waiting for confirmation
            side, lvl, ext, k0, ref = pending
            if i - k0 > (3 if confirm == "engulf" else 6) or bday[i] != bday[k0]: pending = None
            else:
                ok = False
                if confirm == "engulf":
                    body_eng = (side == -1 and c[i] < o[i] and o[i] >= max(o[i-1], c[i-1]) and c[i] <= min(o[i-1], c[i-1])) or \
                               (side == 1 and c[i] > o[i] and o[i] <= min(o[i-1], c[i-1]) and c[i] >= max(o[i-1], c[i-1]))
                    ok = body_eng and ((c[i] < lvl) if side == -1 else (c[i] > lvl))
                else:
                    ok = (c[i] < ref) if side == -1 else (c[i] > ref)
                ext = max(ext, h[i]) if side == -1 else min(ext, l[i])
                if ok and i + 1 < n:
                    stop_px = ext + 0.1 * a[i] if side == -1 else ext - 0.1 * a[i]
                    # opposing pool: nearest unswept swing/PDH-PDL on the other side
                    opp = [x[0] for x in lp if x[0] < c[i]] + ([pdl[i]] if pdl[i] < c[i] else []) if side == -1 else \
                          [x[0] for x in hp if x[0] > c[i]] + ([pdh[i]] if pdh[i] > c[i] else [])
                    tgt = (max(opp) if side == -1 else min(opp)) if opp else np.nan
                    out.append((i + 1, side, stop_px, tgt, k0)); done.add((bday[i], side, m[k0] >= 570))
                    pending = None
                else:
                    pending = (side, lvl, ext, k0, ref)
        if pending is None and inwin[i] and i > 10 and np.isfinite(a[i]):
            for side, pools, extra in ((-1, hp, pdh[i]), (1, lp, pdl[i])):
                if (bday[i], side, m[i] >= 570) in done: continue
                if trend and ((side == 1 and c[i] < ema[i]) or (side == -1 and c[i] > ema[i])): continue
                lv = [x[0] for x in pools] + ([extra] if np.isfinite(extra) else [])
                if side == -1: hit = [L for L in lv if h[i] > L and c[i] < L]
                else: hit = [L for L in lv if l[i] < L and c[i] > L]
                if hit:
                    L = max(hit) if side == -1 else min(hit)
                    ref = l[i-5:i].min() if side == -1 else h[i-5:i].max()
                    pending = (side, L, h[i] if side == -1 else l[i], i, ref)
                    if confirm == "engulf":    # the sweep candle itself may be the engulfing one
                        pass
                    break
        # pools swept by this bar disappear
        highs = [x for x in highs if h[i] <= x[0] and i - x[1] <= lookback]
        lows = [x for x in lows if l[i] >= x[0] and i - x[1] <= lookback]
    return out

def backtest(d, sigs, exit="pool", min_cost_mult=3.0, slip=SLIP):
    o, h, l, c, sp = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "sp"))
    t = d.time.to_numpy(); dow = d.dow.to_numpy(); n = len(d); res = []; busy = -1
    roll = (d.time.dt.hour == 21) & (d.time.dt.minute == 0) if False else None
    utc_day = d.time.dt.normalize().to_numpy()
    for j, s, stop_px, pool, k0 in sigs:
        if j <= busy or j >= n: continue
        e = o[j] + sp[j] + slip if s == 1 else o[j] - slip
        R = (e - stop_px) * s
        if not R > 0: continue
        cost = sp[j] + 2 * slip
        pool_d = (pool - e) * s if np.isfinite(pool) else np.nan
        if exit == "pool": tps = [(1.0, pool_d)]
        elif exit == "3R": tps = [(1.0, 3 * R)]
        else: tps = [(0.5, pool_d), (0.5, 3 * R)]
        if not all(np.isfinite(x[1]) and x[1] > 0 for x in tps): continue
        if tps[0][1] < min_cost_mult * cost: continue
        stop = stop_px; left = [list(x) for x in tps]; pnl = 0.0; frac = 1.0; k = j
        for k in range(j, n):
            hi, lo = (h[k], l[k]) if s == 1 else (h[k] + sp[k], l[k] + sp[k])
            op = o[k] if s == 1 else o[k] + sp[k]
            bull = c[k] >= o[k]
            # stop first if the bar path visits the stop side first
            stop_first = bull if s == 1 else not bull
            hsl = lo <= stop if s == 1 else hi >= stop
            hits = [x for x in left if ((hi >= e + x[1]) if s == 1 else (lo <= e - x[1]))]
            if hsl and (stop_first or not hits):
                fill = (min(stop, op) if s == 1 else max(stop, op)) - s * slip
                pnl += frac * (fill - e) * s; frac = 0; break
            for x in hits:
                pnl += x[0] * x[1]; frac -= x[0]; left.remove(x)
                if exit == "split": stop = e        # move stop to entry after TP1
            if frac <= 1e-9: break
            if hsl:                                  # stop also in this bar after a TP (path: TP first)
                fill = (min(stop, op) if s == 1 else max(stop, op)) - s * slip
                pnl += frac * (fill - e) * s; frac = 0; break
        if frac > 1e-9: continue                     # still open at data end
        nights = len(np.unique(utc_day[j:k + 1])) - 1
        wed = sum(1 for x in np.unique(dow[j:k + 1])[:-1] if x == 2) if nights else 0
        swap = (SWAP_LONG if s == 1 else SWAP_SHORT) * (nights + 2 * wed)
        pnl += swap
        res.append(dict(time=t[j], side=s, R=pnl / R, usd=pnl, risk=R, bars=k - j + 1, session="ny" if k0 is not None and d.m.iat[k0] >= 570 else "london"))
        busy = k
    return pd.DataFrame(res)

def summ(r):
    if len(r) == 0: return dict(n=0)
    x = r.R.to_numpy(); t = x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 2 else 0
    return dict(n=len(x), win=round(100 * (x > 0).mean(), 1), avgR=round(x.mean(), 3), totR=round(x.sum(), 1),
                usd=round(r.usd.sum(), 1), t=round(t, 2))
