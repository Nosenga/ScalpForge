"""EMA(20/50) pullback-bounce (rule set from another AI, 2026-12-19), backtested with real costs.

Long (all true on the signal candle): EMA20 > EMA50; ATR(14)/close > vol%; low <= EMA20; close > EMA20;
close > previous high. Short: mirror. Entry next candle open (buys at ask = bid + spread, + slippage; sells at bid
- slippage). Stop = SL% of entry, target = 2 x SL% (2:1). No exit rule: stop/target only, plus a safety time exit
after 240 candles. Gap-aware stops (filled at the open if price gapped through), stop first if a candle hits both,
shorts close at the ask. One trade at a time. Results in R (1R = the stop distance).

Costs: real per-candle spread from MT5 (gold at least 0.34), slippage per market fill from reports/cost_model.json
(gold 0.27, BTC 7.70) on entry, stop and time exits (a take-profit limit fills at its price).

Usage: python reports/scripts/ema_bounce_backtest.py SYMBOL TF PKL [slippage] [min spread points]
"""
import itertools
import sys

import numpy as np
import pandas as pd

SYM, TF, PKL = sys.argv[1], sys.argv[2], sys.argv[3]
SLIP = float(sys.argv[4]) if len(sys.argv) > 4 else 0.27
MIN_SP = float(sys.argv[5]) if len(sys.argv) > 5 else 34
HOLD = 240


def load():
    d, pt = pd.read_pickle(PKL)
    d = d.reset_index(drop=True)
    d["sp"] = d.spread.clip(lower=MIN_SP) * pt
    c = d.close
    d["e20"], d["e50"] = c.ewm(span=20, adjust=False).mean(), c.ewm(span=50, adjust=False).mean()
    pc = c.shift()
    tr = pd.concat([d.high - d.low, (d.high - pc).abs(), (d.low - pc).abs()], axis=1).max(axis=1)
    d["atrp"] = tr.ewm(alpha=1 / 14, adjust=False).mean() / c * 100
    return d


def signals(d, vol):
    up = (d.e20 > d.e50) & (d.atrp > vol) & (d.low <= d.e20) & (d.close > d.e20) & (d.close > d.high.shift())
    dn = (d.e20 < d.e50) & (d.atrp > vol) & (d.high >= d.e20) & (d.close < d.e20) & (d.close < d.low.shift())
    return np.where(up, 1, np.where(dn, -1, 0))


def run(d, sig, slp, side="both", rr=2.0):
    o, h, l, c, sp = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "sp"))
    t, n = d.time.to_numpy(), len(d)
    out, busy = [], -1
    for i in np.flatnonzero(sig):
        s = int(sig[i])
        if i <= busy or i + 1 >= n or (side == "long" and s < 0):
            continue
        j = i + 1
        e = o[j] + sp[j] + SLIP if s == 1 else o[j] - SLIP
        sd = e * slp / 100
        stp, tgt = e - s * sd, e + s * rr * sd
        res, k = None, j
        for k in range(j, min(n, j + HOLD)):
            hi, lo = (h[k], l[k]) if s == 1 else (h[k] + sp[k], l[k] + sp[k])
            op = o[k] if s == 1 else o[k] + sp[k]
            if (lo <= stp) if s == 1 else (hi >= stp):
                res = ((min(stp, op) if s == 1 else max(stp, op)) - s * SLIP - e) * s
            elif (hi >= tgt) if s == 1 else (lo <= tgt):
                res = rr * sd
            if res is not None:
                break
        if res is None:
            res = ((c[k] if s == 1 else c[k] + sp[k]) - s * SLIP - e) * s
        cost = sp[j] + 2 * SLIP
        out.append(dict(time=t[j], side=s, R=res / sd, usd=res, risk=sd, cost_r=cost / sd))
        busy = k
    return pd.DataFrame(out)


def summ(r):
    if len(r) == 0:
        return dict(n=0)
    x = r.R.to_numpy()
    tt = x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 2 else 0.0
    return dict(n=len(x), win=round(100 * (x > 0).mean(), 1), avgR=round(x.mean(), 3), totR=round(x.sum(), 1),
                t=round(tt, 2), costR=round(r.cost_r.mean(), 2))


if __name__ == "__main__":
    d = load()
    days = (d.time.iloc[-1] - d.time.iloc[0]).days
    print(f"{SYM} {TF}: {d.time.iloc[0]} -> {d.time.iloc[-1]} ({days} days), median ATR {d.atrp.median():.3f}% of price, "
          f"median spread {d.sp.median():.2f}, slippage {SLIP}")
    rt = (d.sp.median() + 2 * SLIP) / d.close.median() * 100
    print(f"Real round-trip cost ~{rt:.3f}% of price. Break-even win rate at SL 0.15%/TP 0.30%: "
          f"{(0.15 + rt) / (0.45):.1%}")
    sig = signals(d, 0.15)
    print(f"Candles passing the 0.15% volatility filter: {(d.atrp > 0.15).mean():.1%}; signals: {np.count_nonzero(sig)}")

    asw = run(d, sig, 0.15)
    print("\nAS WRITTEN (vol 0.15%, SL 0.15%, TP 0.30%, both sides):", summ(asw))
    print("  long only:", summ(run(d, sig, 0.15, "long")))
    end = d.time.iloc[-1]
    for nd in (7, 30):
        print(f"  last {nd} days:", summ(asw[asw.time >= end - pd.Timedelta(days=nd)]) if len(asw) else {})

    V = list(itertools.product((0.0, 0.05, 0.10, 0.15), (0.10, 0.15, 0.20), ("both", "long")))
    res = {}
    for vol, slp, side in V:
        res[(vol, slp, side)] = run(d, signals(d, vol), slp, side)
    name = lambda v: f"vol>{v[0]:.2f}% SL {v[1]:.2f}% TP {2 * v[1]:.2f}% {v[2]}"  # noqa: E731
    rows = pd.DataFrame([dict(variant=name(v), **summ(r)) for v, r in res.items()]).sort_values("avgR", ascending=False)
    pd.set_option("display.width", 200)
    print(f"\n{len(V)} variants (whole period); positive: {(rows.avgR > 0).sum()}")
    print(rows.to_string(index=False))

    split = d.time.iloc[int(len(d) * 0.7)]
    best_v, best = None, -9
    for v, r in res.items():
        p = r[r.time < split] if len(r) else r
        if len(p) >= 30 and p.R.mean() > best:
            best, best_v = p.R.mean(), v
    if best_v:
        r = res[best_v]
        print(f"\nHELD-OUT: best on first 70% = [{name(best_v)}] ({best:+.3f}R) -> last 30%: {summ(r[r.time >= split])}")
    edges = pd.date_range(d.time.iloc[0], d.time.iloc[-1], periods=7)
    wf = []
    for k in range(1, 6):
        bv, b = None, -9
        for v, r in res.items():
            p = r[r.time < edges[k]] if len(r) else r
            if len(p) >= 30 and p.R.mean() > b:
                b, bv = p.R.mean(), v
        if bv is None:
            continue
        cur = res[bv]
        cur = cur[(cur.time >= edges[k]) & (cur.time < edges[k + 1])]
        wf.append(cur)
        print(f"WF window {k + 1}: [{name(bv)}] -> {summ(cur)}")
    print("WALK-FORWARD TOTAL:", summ(pd.concat(wf)) if wf else {})
    rows.to_csv(f"ema_bounce_{SYM}_{TF}.csv", index=False)
