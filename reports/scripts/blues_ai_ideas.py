"""Testing the other AI's five Blues Chaser ideas (2026-12-18)."""
import sys, numpy as np, pandas as pd
from zoneinfo import ZoneInfo
sys.path.insert(0, "/mnt/user-data/uploads/projects/ScalpForge")
from scalpforge.strategies import sweep_signals
from blues_lab import stats
pd.set_option("display.width", 220)
D = "/mnt/user-data/uploads/projects/ScalpForge/state/cache/"
MIN_SPREAD = {"XAUUSD": 34, "USA100": 100}

def load(sym, tf):
    d, pt = pd.read_pickle(D + f"{sym}_{tf}.pkl"); d = d.reset_index(drop=True)
    d["sp"] = d.spread.clip(lower=MIN_SPREAD[sym]) * pt
    ny = d.time.dt.tz_localize("UTC").dt.tz_convert(ZoneInfo("America/New_York"))
    d["nymin"] = ny.dt.hour * 60 + ny.dt.minute
    d["nyday"] = ny.dt.tz_localize(None).dt.normalize()
    return d

def tr(d): return np.maximum(d.high - d.low, np.maximum(abs(d.high - d.close.shift()), abs(d.low - d.close.shift())))

def sim(d, side, tp, sl, start, end, allow=None, slip=0.0, breaker=None):
    """side/tp/sl: per-bar arrays (decided on bar j-1, entered at open of j). Returns net results and gross (before spread+slip).
    breaker=(x, pause_bars): after x net losses in a row, no new trade for pause_bars."""
    o, h, l, c, sp = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "sp"))
    allow = np.ones(len(d), bool) if allow is None else allow
    net, gross = [], []; j = max(start, 300); streak = 0
    while j < end:
        s = side[j - 1]; T = tp[j - 1]; S = sl[j - 1]
        if s == 0 or not allow[j] or not (T > 0 and S > 0): j += 1; continue
        e = (o[j] + sp[j] + slip) if s == 1 else (o[j] - slip)
        tgt = e + s * T; stop = e - s * S; res = None
        for k in range(j, end):
            hi, lo = (h[k], l[k]) if s == 1 else (h[k] + sp[k], l[k] + sp[k])
            op = o[k] if s == 1 else o[k] + sp[k]
            fill = min(stop, op) if s == 1 else max(stop, op)
            hsl = lo <= stop if s == 1 else hi >= stop
            htp = hi >= tgt if s == 1 else lo <= tgt
            bull = c[k] >= o[k]
            if hsl and htp: res = (fill - e) * s - slip if (bull if s == 1 else not bull) else T - slip
            elif hsl: res = (fill - e) * s - slip
            elif htp: res = T - slip      # Blues closes with a market order -> slippage too
            if res is not None: break
        if res is None: break
        net.append(res); gross.append(res + sp[j] + 2 * slip)
        j = k + 1
        if breaker:
            streak = streak + 1 if res < 0 else 0
            if streak >= breaker[0]: j += breaker[1]; streak = 0
    return np.array(net), np.array(gross)

def tt(rows, d, name, side, tp, sl, cut, **kw):
    n = len(d); a, ga = sim(d, side, tp, sl, 0, cut, **kw); b, gb = sim(d, side, tp, sl, cut, n, **kw)
    sa, sb = stats(a), stats(b)
    rows.append(dict(test=name, tr_n=sa["trades"], tr_avg=sa.get("avg_usd"), te_n=sb["trades"], te_win=sb.get("win_pct"),
                     te_avg=sb.get("avg_usd"), te_t=sb.get("t"), te_gross=round(gb.mean(), 3) if len(gb) else None,
                     te_total=sb.get("total_usd"), te_worst=sb.get("worst_run")))

def const(n, v): return np.full(n, float(v))
def rnd(n, seed=0): return np.where(np.random.default_rng(seed).random(n) < .5, 1, -1)

rows = []
for sym, tf, T, S, slip in (("XAUUSD", "M1", 0.5, 5.0, 0.27), ("XAUUSD", "M5", 2.0, 10.0, 0.27), ("USA100", "M1", 2.5, 25.0, 1.85)):
    d = load(sym, tf); n = len(d); cut = int(n * .7); tag = f"{sym} {tf}"
    side = rnd(n); TP, SL = const(n, T), const(n, S)
    tt(rows, d, f"{tag} CURRENT random {T}/{S}", side, TP, SL, cut)
    tt(rows, d, f"{tag} CURRENT + broker slippage {slip}", side, TP, SL, cut, slip=slip)
    # 1. volatility / cost gate: ATR over the last 15 minutes vs k x spread
    bars15 = 15 if tf == "M1" else 3
    vol = tr(d).rolling(bars15).mean().to_numpy()
    for k in (3, 5, 8, 12):
        tt(rows, d, f"{tag} 1. trade only if ATR(15min) >= {k}x spread", side, TP, SL, cut, allow=np.roll(vol >= k * d.sp.to_numpy(), 1))
    # 2. basket of 5 (5 independent slots) vs 1
    allb = [sim(d, rnd(n, s), TP, SL, cut, n)[0] for s in range(5)]
    b5 = np.concatenate(allb); eq = sum(np.cumsum(x)[-1] for x in allb)
    rows.append(dict(test=f"{tag} 2. basket of 5 at once (5 slots)", te_n=len(b5), te_win=round(100 * (b5 > 0).mean(), 1),
                     te_avg=round(b5.mean(), 3), te_total=round(eq, 1)))
    # 3. stop beyond the wick of the last N candles (at least the fixed stop / or instead of it)
    L, H = d.low.to_numpy(), d.high.to_numpy(); C = d.close.to_numpy()
    for N in (1, 5, 15):
        lo = pd.Series(L).rolling(N).min().to_numpy(); hi = pd.Series(H).rolling(N).max().to_numpy()
        wick = np.where(side == 1, C - lo, hi - C) + d.sp.to_numpy()
        tt(rows, d, f"{tag} 3. stop just beyond last {N} candle(s) wick", side, TP, wick, cut)
        tt(rows, d, f"{tag} 3. stop = farther of fixed and {N}-candle wick", side, TP, np.maximum(SL, wick), cut)
    # 4. circuit breaker: X net losses in a row -> pause 1 hour
    for x in (1, 2, 3):
        tt(rows, d, f"{tag} 4. pause 1h after {x} net loss(es) in a row", side, TP, SL, cut, breaker=(x, 60 if tf == "M1" else 12))
    # 5. NY open only (09:30-11:00 New York)
    nyw = ((d.nymin >= 570) & (d.nymin < 660)).to_numpy()
    tt(rows, d, f"{tag} 5. random, NY open 09:30-11:00 only", side, TP, SL, cut, allow=nyw)
    sig, stopd = sweep_signals(d.drop(columns=["sp", "nymin", "nyday"]), levels="both", window="open", lookback=5, wait=6)
    sig, stopd = sig.to_numpy(), stopd.to_numpy()
    # session VWAP from the NY 09:30 open (tick volume)
    pv = (d.close * d.volume).where(d.nymin >= 570, 0).groupby(d.nyday).cumsum(); vv = d.volume.where(d.nymin >= 570, 0).groupby(d.nyday).cumsum()
    vwap = (pv / vv.replace(0, np.nan)).to_numpy()
    vol_up = (d.volume > d.volume.rolling(5).mean().shift()).to_numpy()
    vw_ok = np.where(sig == 1, C > vwap, np.where(sig == -1, C < vwap, False))
    tt(rows, d, f"{tag} 5. NY sweep + BOS entry, Blues exit {T}/{S}", sig, TP, SL, cut)
    tt(rows, d, f"{tag} 5. NY sweep + BOS entry, structural stop, 2R target", sig, 2 * stopd, stopd, cut)
    tt(rows, d, f"{tag} 5. ... + VWAP side + rising volume, Blues exit", np.where(vw_ok & vol_up, sig, 0), TP, SL, cut)
    tt(rows, d, f"{tag} 5. ... + VWAP side + rising volume, 2R", np.where(vw_ok & vol_up, sig, 0), 2 * stopd, stopd, cut)
df = pd.DataFrame(rows); df.to_csv("ai_ideas.csv", index=False)
print(df.to_string(index=False))
