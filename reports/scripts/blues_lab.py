"""Blues Chaser lab: one 0.01-lot gold trade at a time, re-entered on the next bar after each exit
(what the live risk guard allows). Real HFM demo spread per bar. Bar path: bullish bar O->L->H->C,
bearish O->H->L->C (TP/SL inside one bar resolved by that path; 'worst' mode = loss first)."""
import sys, numpy as np, pandas as pd
D = "/mnt/user-data/uploads/projects/ScalpForge/state/cache/"

def load(tf):
    d, pt = pd.read_pickle(D + f"XAUUSD_{tf}.pkl")
    d = d.reset_index(drop=True)
    d["sp"] = d.spread.clip(lower=34) * pt   # 0 spread rows are data gaps; HFM gold is >= 0.34
    return d

def ema(x, n): return pd.Series(x).ewm(span=n, adjust=False).mean().to_numpy()
def atr(d, n=14):
    tr = np.maximum(d.high - d.low, np.maximum(abs(d.high - d.close.shift()), abs(d.low - d.close.shift())))
    return tr.rolling(n).mean().to_numpy()

def directions(d, rule, seed=0):
    c = d.close.to_numpy(); n = len(c)
    if rule == "random":
        return np.where(np.random.default_rng(seed).random(n) < .5, 1, -1)
    if rule == "trend_ema50_200":            # with the slower trend
        return np.where(ema(c, 50) > ema(c, 200), 1, -1)
    if rule == "momentum_1":                 # same way as the last candle
        return np.where(d.close >= d.open, 1, -1)
    if rule == "reversal_1":                 # against the last candle
        return np.where(d.close >= d.open, -1, 1)
    if rule == "momentum_20":                # same way as the last 20 candles
        return np.where(c >= np.roll(c, 20), 1, -1)
    if rule == "reversal_rsi":               # RSI(14) stretched -> fade, else 0 (no trade)
        delta = np.diff(c, prepend=c[0]); up = pd.Series(np.maximum(delta, 0)).ewm(alpha=1/14).mean()
        dn = pd.Series(np.maximum(-delta, 0)).ewm(alpha=1/14).mean(); rsi = (100 - 100 / (1 + up / dn)).to_numpy()
        return np.where(rsi < 30, 1, np.where(rsi > 70, -1, 0))
    if rule == "trend_pullback":             # trend by EMA200, enter after a counter candle
        t = np.where(ema(c, 50) > ema(c, 200), 1, -1); last = np.where(d.close >= d.open, 1, -1)
        return np.where(last != t, t, 0)
    if rule == "donchian20":                 # breakout of the last 20 highs/lows, else no trade
        hi = d.high.rolling(20).max().shift().to_numpy(); lo = d.low.rolling(20).min().shift().to_numpy()
        return np.where(c > hi, 1, np.where(c < lo, -1, 0))
    raise ValueError(rule)

def hours_mask(d, hours):
    if hours is None: return np.ones(len(d), bool)
    h = d.time.dt.hour.to_numpy()          # broker time (UTC+2)
    return np.isin(h, hours)

def run(d, dirs, tp, sl, mode="path", allow=None, max_bars=None, be=None, start=0, end=None, tp_atr=None, sl_atr=None):
    """Returns array of per-trade results in $ for 0.01 lot (1.0 price = $1)."""
    o, h, l, c, sp = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "sp"))
    A = atr(d) if (tp_atr or sl_atr) else None
    n = len(d) if end is None else end; out = []; j = max(start, 201)
    allow = np.ones(len(d), bool) if allow is None else allow
    while j < n:
        side = dirs[j - 1]                  # decided on the closed bar, entered at this bar's open
        if side == 0 or not allow[j]:
            j += 1; continue
        T = tp_atr * A[j - 1] if tp_atr else tp; S = sl_atr * A[j - 1] if sl_atr else sl
        if not (T > 0 and S > 0): j += 1; continue
        e = o[j] + sp[j] if side == 1 else o[j]        # buy at ask, sell at bid (bid prices in data)
        stop = e - side * S; tgt = e + side * T; res = None; k = j
        moved_be = False
        for k in range(j, n):
            # prices at which a BUY closes = bid; a SELL closes = ask = bid + spread
            if side == 1: hi, lo = h[k], l[k]
            else: hi, lo = h[k] + sp[k], l[k] + sp[k]
            bull = c[k] >= o[k]
            hit_sl = (lo <= stop) if side == 1 else (hi >= stop)
            hit_tp = (hi >= tgt) if side == 1 else (lo <= tgt)
            # a stop is a market order: if the bar opens past it, the fill is the open (gap), not the stop
            op = o[k] if side == 1 else o[k] + sp[k]
            fill = min(stop, op) if side == 1 else max(stop, op)
            if hit_sl and hit_tp:
                if mode == "worst": first_sl = True
                else:  # bullish bar visits low first; for a buy the low is the stop side
                    first_sl = bull if side == 1 else not bull
                res = (fill - e) * side if first_sl else T
            elif hit_sl:
                res = (fill - e) * side
            elif hit_tp:
                res = T
            if res is not None: break
            if be and not moved_be:
                fav = (hi - e) if side == 1 else (e - lo)
                if fav >= be * T: stop = e; moved_be = True
            if max_bars and k - j + 1 >= max_bars:
                px = c[k] if side == 1 else c[k] + sp[k]
                res = (px - e) * side; break
        if res is None: break
        out.append(res); j = k + 1
    return np.array(out)

def stats(r, sl=None):
    if len(r) == 0: return dict(trades=0)
    t = r.mean() / (r.std(ddof=1) / np.sqrt(len(r))) if len(r) > 2 and r.std() > 0 else 0
    return dict(trades=len(r), win_pct=round(100 * (r > 0).mean(), 1), avg_usd=round(r.mean(), 3),
                total_usd=round(r.sum(), 1), t=round(t, 2), worst_run=round(maxdd(r), 1))

def maxdd(r):
    eq = np.cumsum(r); return float((np.maximum.accumulate(eq) - eq).max()) if len(r) else 0.0
