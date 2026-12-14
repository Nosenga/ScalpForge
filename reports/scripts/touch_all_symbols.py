import sys, json, csv
sys.path.insert(0, r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge")
import numpy as np, pandas as pd
from scalpforge.strategies import signals, atr, ema, SESSIONS

ROOT = r"C:\Users\godfr\OneDrive\Desktop\projects\ScalpForge"
PARAMS = {}
with open(ROOT + r"\reports\backtest.csv", encoding="utf-8") as f:
    for r in csv.DictReader(f):
        if r["strategy"] == "donchian_break" and r["tf"] == "M5":
            PARAMS[r["symbol"]] = json.loads(r["params"])
HOLD = 180

def sim(symbol, slip_frac=0.0):
    p = PARAMS[symbol]; SL_ATR, RR, FRAC, SESS = p["sl_atr"], p["rr"], p["spread_frac"], p["session"]
    m5, pt = pd.read_pickle(ROOT + rf"\state\cache\{symbol}_M5.pkl"); m1, _ = pd.read_pickle(ROOT + rf"\state\cache\{symbol}_M1.pkl")
    m5 = m5.reset_index(drop=True); m1 = m1.reset_index(drop=True)
    sig = signals(m5, "donchian_break", SL_ATR, RR, SESS)
    a = atr(m5); hot = a > a.rolling(100).median(); e50 = ema(m5["close"], 50)
    hi = m5["high"].rolling(20).max().shift(); lo = m5["low"].rolling(20).min().shift()
    o1, h1, l1, c1 = (m1[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    sp1 = m1["spread"].to_numpy(float) * pt
    t1 = m1["time"].to_numpy(); k5 = np.searchsorted(m5["time"].to_numpy(), t1, side="right") - 1
    hrs = m1["time"].dt.hour.to_numpy(); s0, s1 = SESSIONS[SESS]

    def exit_sim(j, side, entry, sld, tpd, target_on_fill_bar):
        stop = entry - side * sld; tgt = entry + side * tpd
        for k in range(j, min(j + HOLD, len(m1))):
            sp = sp1[k]
            hh, ll, oo = (h1[k], l1[k], o1[k]) if side == 1 else (h1[k] + sp, l1[k] + sp, o1[k] + sp)
            if side == 1:
                if k > j and oo <= stop: return (oo - entry) / sld, k
                if ll <= stop: return -1.0, k
                if hh >= tgt and (k > j or target_on_fill_bar): return (tgt - entry) / sld, k
            else:
                if k > j and oo >= stop: return (entry - oo) / sld, k
                if hh >= stop: return -1.0, k
                if ll <= tgt and (k > j or target_on_fill_bar): return (entry - tgt) / sld, k
        k = min(j + HOLD, len(m1)) - 1
        px = c1[k] if side == 1 else c1[k] + sp1[k]
        return (px - entry) * side / sld, k

    first5 = {}
    for j, kk in enumerate(k5):
        first5.setdefault(kk, j)
    res = {"close": [], "touch": []}
    busy = -1
    for i in np.flatnonzero(sig["signal"].to_numpy() != 0):
        j = first5.get(i + 1)
        if j is None or j <= busy: continue
        side = int(sig["signal"].iat[i]); sld = sig["sl"].iat[i]; tpd = sig["tp"].iat[i]
        if m5["spread"].iat[i] * pt > FRAC * sld: continue
        entry = (o1[j] + sp1[j] if side == 1 else o1[j]) + side * slip_frac * sld
        r, ke = exit_sim(j, side, entry, sld, tpd, True)
        res["close"].append((t1[j], r)); busy = ke
    busy = -1
    for i in range(211, len(m5)):
        if i not in first5 or not hot.iat[i - 1]: continue
        up, dn = hi.iat[i], lo.iat[i]
        cu, cd = up > e50.iat[i - 1], dn < e50.iat[i - 1]
        if not (cu or cd): continue
        j = first5[i]
        while j < len(m1) and k5[j] == i:
            if j <= busy or not (s0 <= hrs[j] < s1): j += 1; continue
            side = (1 if cu and h1[j] > up else 0) + (-1 if cd and l1[j] < dn else 0)
            if cu and cd and h1[j] > up and l1[j] < dn: break
            if side == 0: j += 1; continue
            sld = SL_ATR * a.iat[i - 1]
            if sp1[j] > FRAC * sld: break
            lvl = up if side == 1 else dn
            fill = max(lvl, o1[j]) if side == 1 else min(lvl, o1[j])
            entry = (fill + sp1[j] if side == 1 else fill) + side * slip_frac * sld
            r, ke = exit_sim(j, side, entry, sld, RR * sld, False)   # worst case on the fill minute
            res["touch"].append((t1[j], r)); busy = ke
            break
    start = pd.Timestamp(m1["time"].iloc[0]) + pd.Timedelta(days=2)
    cut = pd.Timestamp(m1["time"].iloc[int(len(m1) * 0.7)])
    out = {"period": f"{start:%Y-%m-%d} to {m1['time'].iloc[-1]:%Y-%m-%d}", "cut": f"{cut:%Y-%m-%d}", "params": p}
    for k, tr in res.items():
        tr = [x for x in tr if pd.Timestamp(x[0]) >= start]
        for part, sel in (("all", tr), ("older", [x for x in tr if pd.Timestamp(x[0]) < cut]),
                          ("newer", [x for x in tr if pd.Timestamp(x[0]) >= cut])):
            r = np.array([x[1] for x in sel])
            out[f"{k}_{part}"] = {"n": len(r), "win": round(float((r > 0).mean() * 100), 1) if len(r) else None,
                                 "avg": round(float(r.mean()), 3) if len(r) else None,
                                 "t": round(float(r.mean() / (r.std(ddof=1) / np.sqrt(len(r)))), 2) if len(r) > 1 else None,
                                 "tot": round(float(r.sum()), 1)}
    return out

allres = {}
for sym in ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD"]:
    o = sim(sym); o5 = sim(sym, slip_frac=0.05)
    allres[sym] = {"base": o, "slip5pct": o5}
    print(sym, o["period"], o["params"])
    for k in ("close", "touch"):
        a, ol, nw, sl = o[f"{k}_all"], o[f"{k}_older"], o[f"{k}_newer"], o5[f"{k}_all"]
        print(f"  {k:5} ALL n={a['n']} win={a['win']} avg={a['avg']} t={a['t']} tot={a['tot']} | older {ol['avg']} (n {ol['n']}) | newer {nw['avg']} (n {nw['n']}) | 5%-of-stop slip {sl['avg']}")
json.dump(allres, open(sys.argv[1], "w"), indent=1, default=str)
