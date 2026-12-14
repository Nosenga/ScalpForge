import sys
sys.path.insert(0, r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge")
import numpy as np, pandas as pd
from scalpforge.strategies import signals, atr, ema
from scalpforge import backtest as bt

R = r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge\state\cache\\"
m5, pt = pd.read_pickle(R + "XAUUSD_M5.pkl"); m1, _ = pd.read_pickle(R + "XAUUSD_M1.pkl")
m5 = m5.reset_index(drop=True); m1 = m1.reset_index(drop=True)
SL_ATR, RR, FRAC, HOLD = 2.5, 2.0, 0.10, 180          # live params; 36 M5 candles = 180 M1 candles

# M5 indicators
sig = signals(m5, "donchian_break", SL_ATR, RR, "all")
a = atr(m5); hot = a > a.rolling(100).median(); e50 = ema(m5["close"], 50)
hi = m5["high"].rolling(20).max().shift(); lo = m5["low"].rolling(20).min().shift()

o1, h1, l1, c1 = (m1[k].to_numpy(float) for k in ("open", "high", "low", "close"))
t1 = m1["time"].to_numpy()
m5t = m5["time"].to_numpy()
# map each M1 candle to its M5 candle
k5 = np.searchsorted(m5t, t1, side="right") - 1

def exit_sim(j, side, entry, sld, tpd, mult, start_same_bar, start_same_bar_target=True):
    """Walk M1 candles from j. BUY: exits on bid (candle). SELL: exits on ask (candle + spread)."""
    stop = entry - side * sld; tgt = entry + side * tpd
    first = j if start_same_bar else j + 1   # worst case: the fill candle can stop you but not pay the target
    for k in range(first, min(j + HOLD, len(m1))):
        sp = m1["spread"].iat[k] * pt * mult
        hh, ll, oo = (h1[k], l1[k], o1[k]) if side == 1 else (h1[k] + sp, l1[k] + sp, o1[k] + sp)
        if side == 1:
            if k > j and oo <= stop: return (oo - entry) / sld, k
            if ll <= stop: return -1.0, k
            if hh >= tgt and not (k == j and not start_same_bar_target): return (tgt - entry) / sld, k
        else:
            if k > j and oo >= stop: return (entry - oo) / sld, k
            if hh >= stop: return -1.0, k
            if ll <= tgt and not (k == j and not start_same_bar_target): return (entry - tgt) / sld, k
    k = min(j + HOLD, len(m1)) - 1
    sp = m1["spread"].iat[k] * pt * mult
    px = c1[k] if side == 1 else c1[k] + sp
    return (px - entry) * side / sld, k

def run(mode, mult=1.0, pessimistic=True, slip=0.0):
    trades, busy = [], -1
    if mode == "close":
        idx = np.flatnonzero(sig["signal"].to_numpy() != 0)
        for i in idx:
            if i + 1 >= len(m5): continue
            js = np.flatnonzero(k5 == i + 1)
            if not len(js): continue
            j = js[0]
            if j <= busy: continue
            side = int(sig["signal"].iat[i]); sld = sig["sl"].iat[i]; tpd = sig["tp"].iat[i]
            if m5["spread"].iat[i] * pt > FRAC * sld: continue
            sp = m1["spread"].iat[j] * pt * mult
            entry = o1[j] + sp if side == 1 else o1[j]
            entry += side * slip
            r, ke = exit_sim(j, side, entry, sld, tpd, mult, True, True)
            trades.append((t1[j], side, r)); busy = ke
        return trades
    # touch: during M5 candle i, enter as soon as the bid breaks the prior 20-candle high/low
    for i in range(211, len(m5)):
        if not hot.iat[i - 1]: continue
        up_lvl, dn_lvl = hi.iat[i], lo.iat[i]
        can_up, can_dn = up_lvl > e50.iat[i - 1], dn_lvl < e50.iat[i - 1]
        if not (can_up or can_dn): continue
        js = np.flatnonzero(k5 == i)
        for j in js:
            if j <= busy: continue
            side = 0
            if can_up and h1[j] > up_lvl: side = 1
            if can_dn and l1[j] < dn_lvl: side = -1 if side == 0 else 2
            if side == 2: break                      # both in one minute: skip (unknown order)
            if side == 0: continue
            sld = SL_ATR * a.iat[i - 1]; tpd = RR * sld
            sp_raw = m1["spread"].iat[j] * pt
            if sp_raw > FRAC * sld: break
            sp = sp_raw * mult
            lvl = up_lvl if side == 1 else dn_lvl
            # stop order: fill at the level (or the open if it gapped through)
            fill_bid = max(lvl, o1[j]) if side == 1 else min(lvl, o1[j])
            entry = (fill_bid + sp if side == 1 else fill_bid) + side * slip
            r, ke = exit_sim(j, side, entry, sld, tpd, mult, True, not pessimistic) if pessimistic \
                else exit_sim(j, side, entry, sld, tpd, mult, False)
            trades.append((t1[j], side, r)); busy = ke
            break
    return trades

def st(tr):
    r = np.array([x[2] for x in tr])
    if not len(r): return dict(n=0)
    return dict(n=len(r), win=round((r > 0).mean() * 100, 1), avg=round(r.mean(), 3),
                t=round(r.mean() / (r.std(ddof=1) / np.sqrt(len(r))), 2), total=round(r.sum(), 1))

start = pd.Timestamp(m1["time"].iloc[0]) + pd.Timedelta(days=2)   # M1 history only
cut = pd.Timestamp(m1["time"].iloc[int(len(m1) * 0.7)])
print("M1 period", start, "->", m1["time"].iloc[-1], "| split at", cut)
rows = []
for name, mode, kw in [("Wait for close (live)", "close", {}),
                       ("Enter on touch (worst-case fill order)", "touch", {"pessimistic": True}),
                       ("Enter on touch (best-case fill order)", "touch", {"pessimistic": False}),
                       ("Enter on touch, worst case, $0.20 slippage", "touch", {"pessimistic": True, "slip": 0.20}),
                       ("Enter on touch, worst case, $0.50 slippage", "touch", {"pessimistic": True, "slip": 0.50}),
                       ("Wait for close, $0.20 slippage", "close", {"slip": 0.20})]:
    for mult in (1.0, 1.5):
        tr = [x for x in run(mode, mult, **kw) if pd.Timestamp(x[0]) >= start]
        older = [x for x in tr if pd.Timestamp(x[0]) < cut]; newer = [x for x in tr if pd.Timestamp(x[0]) >= cut]
        rows.append((name, mult, st(tr), st(older), st(newer)))
for name, mult, a_, o_, n_ in rows:
    f = lambda d: f"{d['n']:>4} tr {d.get('win',0):>5}% {d.get('avg',0):+.3f}R t {d.get('t',0):+.2f} tot {d.get('total',0):+.1f}"
    print(f"{name:<44} x{mult}: ALL {f(a_)} | OLDER {f(o_)} | NEWER {f(n_)}")
# sanity: the M5-only backtester on the same period
s2 = sig.copy(); s2.loc[m5["time"] < start, "signal"] = 0
print("M5 backtester, close entry, same period:", bt.stats(bt.run(m5, s2, pt, max_hold=36, max_spread_frac=FRAC)))
