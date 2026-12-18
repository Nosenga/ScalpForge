"""Backtest of the AI Desk parts that CAN be backtested: SCAN + VET + RISK (+ SIZE only scales $), gold M5, full costs.

News (CRAWLER/SOCIAL) is NOT here: there is no free archive of timestamped headlines, so the news vote can only
be judged forward from state/ai_desk_log.jsonl.

Rules, as in strategies/ai_desk.py:
  SCAN  03:00-11:00 New York; Asian range = 19:00-03:00 NY (>= 48 candles); last closed M5 within 0.3 x ATR(14)
        of the Asia high -> BUY, of the low -> SELL (the nearer one). Stop: 'mid' = close to mid-range,
        'atr' = 1.5 ATR; never under 0.5 ATR. Target RR x stop.
  VET   EMA(20) of CLOSED M15 candles (built from M5) rising for BUY / falling for SELL.
  RISK  spread <= 25% of stop; no new trade after 3 losing trades in a UTC day; one position at a time.
Fills: next candle open; buys at ask (+ spread), sells at bid; 0.27 slippage on every market fill (entry, stop,
time exit); gap-aware stops; bar path O-L-H-C (bull) / O-H-L-C (bear), stop first when both are hit in one bar.
Time exit after 36 candles (3 hours, the bot's M5 max hold). No rollover is crossed, so no swap.
Walk-forward: 6 equal windows; for windows 2-6 pick the best variant on all earlier data (>= 30 trades), score it on
the next window only. $ are per 0.01 lot ($1 per 1.00 gold move).

Usage: python reports/scripts/ai_desk_backtest.py [path/to/SYMBOL_M5.pkl] [slippage] [min spread points]
  gold (default): state/cache/XAUUSD_M5.pkl 0.27 34
  BTC:            state/cache/BTCUSD_M5.pkl 7.7 0     (slippage measured in reports/cost_model.json)
"""
import itertools
import sys
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

PKL = sys.argv[1] if len(sys.argv) > 1 else "state/cache/XAUUSD_M5.pkl"
SLIP = float(sys.argv[2]) if len(sys.argv) > 2 else 0.27
MIN_SPREAD_PTS = float(sys.argv[3]) if len(sys.argv) > 3 else 34
HOLD = 36


def load(path):
    d, pt = pd.read_pickle(path)
    d = d.reset_index(drop=True)
    d["sp"] = d.spread.clip(lower=MIN_SPREAD_PTS) * pt
    ny = d.time.dt.tz_localize("UTC").dt.tz_convert(ZoneInfo("America/New_York"))
    d["m"] = ny.dt.hour * 60 + ny.dt.minute
    d["day"] = ny.dt.tz_localize(None).dt.normalize()
    d["uday"] = d.time.dt.normalize()
    pc = d.close.shift()
    tr = pd.concat([d.high - d.low, (d.high - pc).abs(), (d.low - pc).abs()], axis=1).max(axis=1)
    d["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    # M15 EMA20 slope known at each M5 close: last fully closed 15-minute candle
    m15 = d.set_index("time").close.resample("15min", label="left", closed="left").last().dropna()
    e = m15.ewm(span=20, adjust=False).mean()
    slope = (e - e.shift()).rename("slope")
    closed_start = (d.time + pd.Timedelta(minutes=5)).dt.floor("15min") - pd.Timedelta(minutes=15)
    d["slope"] = closed_start.map(slope).to_numpy(float)
    return d


def run(d, stop="mid", rr=3.0, vet=True, near=0.3, one_a_day=False, risk=True):
    o, h, l, c, sp, a, m = (d[k].to_numpy(float) for k in ("open", "high", "low", "close", "sp", "atr", "m"))
    slope, t, day, uday = d.slope.to_numpy(float), d.time.to_numpy(), d.day.to_numpy(), d.uday.to_numpy()
    n = len(d)
    asia = (m >= 19 * 60) | (m < 3 * 60)
    sess = np.where(m >= 19 * 60, day + np.timedelta64(1, "D"), day)
    g = pd.DataFrame({"s": sess, "h": h, "l": l})[asia].groupby("s")
    rh, rl, cnt = g.h.max(), g.l.min(), g.h.size()
    out, busy, losses, traded = [], -1, {}, set()
    for i in np.flatnonzero((m >= 3 * 60) & (m < 11 * 60)):
        dd = day[i]
        if i <= busy or i + 1 >= n or dd not in rh.index or cnt[dd] < 48 or not np.isfinite(a[i]):
            continue
        if one_a_day and dd in traded:
            continue
        H, L = rh[dd], rl[dd]
        dh, dl = abs(c[i] - H), abs(c[i] - L)
        s = 1 if dh <= near * a[i] and dh <= dl else -1 if dl <= near * a[i] else 0
        if s == 0:
            continue
        if vet and not (np.isfinite(slope[i]) and slope[i] * s > 0):
            continue
        sd = (c[i] - (H + L) / 2) * s if stop == "mid" else 1.5 * a[i]
        sd = max(sd, 0.5 * a[i])
        j = i + 1
        if risk and (sp[j] > 0.25 * sd or losses.get(uday[j], 0) >= 3):
            continue
        e = o[j] + sp[j] + SLIP if s == 1 else o[j] - SLIP
        stp, tgt = e - s * sd, e + s * rr * sd
        res = None
        for k in range(j, min(n, j + HOLD)):
            hi, lo = (h[k], l[k]) if s == 1 else (h[k] + sp[k], l[k] + sp[k])      # shorts close at ask
            op = o[k] if s == 1 else o[k] + sp[k]
            hsl = lo <= stp if s == 1 else hi >= stp
            htp = hi >= tgt if s == 1 else lo <= tgt
            fill = (min(stp, op) if s == 1 else max(stp, op)) - s * SLIP
            if hsl:
                res = (fill - e) * s
            elif htp:
                res = rr * sd
            if res is not None:
                break
        if res is None:
            k = min(n, j + HOLD) - 1
            res = ((c[k] if s == 1 else c[k] + sp[k]) - s * SLIP - e) * s
        out.append(dict(time=t[j], side=s, R=res / sd, usd=res, risk=sd))
        traded.add(dd)
        if res < 0:
            losses[uday[j]] = losses.get(uday[j], 0) + 1
        busy = k
    return pd.DataFrame(out)


def summ(r):
    if len(r) == 0:
        return dict(n=0)
    x = r.R.to_numpy()
    tt = x.mean() / (x.std(ddof=1) / np.sqrt(len(x))) if len(x) > 2 else 0
    return dict(n=len(x), win=round(100 * (x > 0).mean(), 1), avgR=round(x.mean(), 3), totR=round(x.sum(), 1),
                usd=round(r.usd.sum(), 1), t=round(tt, 2))


if __name__ == "__main__":
    d = load(PKL)
    print(f"Data {d.time.iloc[0]} -> {d.time.iloc[-1]}, {len(d)} M5 candles")
    edges = pd.date_range(d.time.iloc[0], d.time.iloc[-1], periods=7)
    win = lambda r, k: r[(r.time >= edges[k]) & (r.time < edges[k + 1])] if len(r) else r  # noqa: E731

    spec = run(d)
    print("\nAS SPECIFIED (mid stop, 3R, VET on, RISK on):", summ(spec))
    print("  by window R:", [round(win(spec, k).R.sum(), 1) for k in range(6)])
    print("  longs:", summ(spec[spec.side == 1]), " shorts:", summ(spec[spec.side == -1]))
    print("  SCAN only (no VET):", summ(run(d, vet=False)))
    print("  SCAN + VET, no RISK rules:", summ(run(d, risk=False)))

    V = list(itertools.product(("mid", "atr"), (1.0, 2.0, 3.0), (True, False), (0.2, 0.3, 0.5), (False, True)))
    name = lambda v: f"stop {v[0]}, {v[1]:g}R, VET {'on' if v[2] else 'off'}, near {v[3]} ATR, {'1/day' if v[4] else 'any'}"  # noqa: E731
    res = {v: run(d, v[0], v[1], v[2], v[3], v[4]) for v in V}
    rows = pd.DataFrame([dict(variant=name(v), **summ(r)) for v, r in res.items()]).sort_values("avgR", ascending=False)
    rows.to_csv("ai_desk_variants" + ("" if "XAUUSD" in PKL else "_" + PKL.replace("\\", "/").split("/")[-1].split("_")[0]) + ".csv", index=False)
    pd.set_option("display.width", 200)
    print(f"\n{len(V)} variants; positive: {(rows.avgR > 0).sum()}; mean avgR {rows.avgR.mean():.3f}")
    print(rows.head(6).to_string(index=False))
    print(rows.tail(3).to_string(index=False))
    vet_on = rows[rows.variant.str.contains("VET on")].avgR.mean()
    vet_off = rows[rows.variant.str.contains("VET off")].avgR.mean()
    print(f"VET effect across variants: on {vet_on:.3f}R vs off {vet_off:.3f}R")

    wf = []
    for k in range(1, 6):
        best, bv = -9, None
        for v, r in res.items():
            p = r[r.time < edges[k]] if len(r) else r
            if len(p) >= 30 and p.R.mean() > best:
                best, bv = p.R.mean(), v
        cur = win(res[bv], k)
        wf.append(cur)
        print(f"WF window {k + 1} from {edges[k].date()}: picked [{name(bv)}] ({best:+.3f}R before) -> {summ(cur)}")
    print("WALK-FORWARD TOTAL:", summ(pd.concat(wf)))
