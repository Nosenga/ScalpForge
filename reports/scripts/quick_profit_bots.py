# "Close as soon as it's in profit" bots, honestly simulated on HFM demo M1 candles with real spread.
import sys, numpy as np, pandas as pd
sys.path.insert(0, "/mnt/user-data/uploads/projects/ScalpForge")
from scalpforge.strategies import signals
D = "/mnt/user-data/uploads/projects/ScalpForge/state/cache/"
# money per 1.0 price move for 0.01 lot: gold 1oz -> $1; EURUSD 1000 units -> $1000 per 1.0 (i.e. $0.10/pip); USDJPY ~1000 units -> 1000/price $
ACCT = 90.0
LEV = 1000
def MARGIN01(sym, px):  # $ margin for 0.01 lot at 1:LEV
    return {'XAUUSD': px, 'EURUSD': 1000 * px}.get(sym, 1000.0) / LEV   # ~R1,650 demo in USD
def load(sym):
    m1, pt = pd.read_pickle(D + f"{sym}_M1.pkl"); m5, _ = pd.read_pickle(D + f"{sym}_M5.pkl")
    m1 = m1.reset_index(drop=True); m5 = m5.reset_index(drop=True)
    return m1, m5, pt
def mult(sym, px):  # $ per 1.0 price move, 0.01 lot
    return {"XAUUSD": 1.0, "EURUSD": 1000.0}.get(sym, 1000.0 / px)

def single_nostop(sym, m1, pt, entries_fn, target_usd=0.5, stop_usd=None, acct=ACCT):
    """One 0.01 position at a time. Close the moment floating P/L >= target. Optional $ stop.
    Account blows when floating loss >= equity. After a blow-up, restart with a fresh account."""
    o, h, l, c = (m1[k].to_numpy(float) for k in ("open", "high", "low", "close")); sp = m1.spread.to_numpy(float) * pt
    n = len(m1); t = m1.time.to_numpy()
    wins = losses = blows = 0; first = None; pnl = 0.0; eq = acct; worst_float = 0.0; held = []; k = 0
    k = -1
    for j, side in entries_fn(n):
        if j <= k or j >= n: continue
        mu = mult(sym, c[j]); e = o[j] + sp[j] if side == 1 else o[j]
        tgt = target_usd / mu; out = None
        for k in range(j, n):
            adverse = (l[k] - e) if side == 1 else (e - (h[k] + sp[k]))
            fav = (h[k] - e) if side == 1 else (e - (l[k] + sp[k]))
            worst_float = min(worst_float, adverse * mu)
            if stop_usd is not None and adverse * mu <= -stop_usd: out = ("loss", -stop_usd); break
            if adverse * mu <= -eq: out = ("blow", -eq); break
            if fav >= tgt and k > j: out = ("win", target_usd); break
        if out is None: break
        kind, r = out; pnl += r; eq += r; held.append(k - j)
        if kind == "win": wins += 1
        elif kind == "loss": losses += 1
        else:
            blows += 1; eq = acct
            if first is None: first = (m1.time.iat[k] - m1.time.iat[0]).total_seconds() / 86400
    tot = wins + losses + blows
    return dict(trades=tot, win_pct=round(100 * wins / max(tot, 1), 2), losses=losses, blowups=blows, pnl_usd=round(pnl, 2),
                worst_floating_usd=round(worst_float, 1), longest_hold_h=round(max(held) / 60, 1) if held else 0, days_to_first_blowup=round(first, 1) if first is not None else 99)

def random_entries(seed):
    rng = np.random.default_rng(seed)
    def f(n):
        for j in range(60, n):
            yield (j, 1 if rng.random() < .5 else -1)
    return f

def donchian_entries(m1, m5, pt):
    sig = signals(m5, "donchian_break", 2.5, 2.0, "all")
    k5 = np.searchsorted(m5.time.to_numpy(), m1.time.to_numpy(), side="right") - 1
    first5 = {}
    for j, kk in enumerate(k5): first5.setdefault(kk, j)
    L = []
    for i in np.flatnonzero(sig.signal.to_numpy() != 0):
        j = first5.get(i + 1)
        if j is not None and j > 0 and m5.spread.iat[i] * pt <= 0.1 * sig.sl.iat[i]:
            L.append((j, int(sig.signal.iat[i]), sig.sl.iat[i], sig.tp.iat[i]))
    return L

def grid_martingale(sym, m1, pt, step_usd=3.0, target_usd=0.5, mult_lot=2.0, acct=ACCT, seed=1):
    """Classic 'never loses' grid: open 0.01, add a bigger position every $step against, close all at +$target net."""
    o, h, l, c = (m1[k].to_numpy(float) for k in ("open", "high", "low", "close")); sp = m1.spread.to_numpy(float) * pt
    rng = np.random.default_rng(seed); n = len(m1); mu = mult(sym, c[0])
    eq = acct; wins = blows = 0; pnl = 0.0; maxlvl = 0; first = None; j = 60; worst = 0.0; lvls = []
    while j < n:
        side = 1 if rng.random() < .5 else -1
        pos = [((o[j] + sp[j]) if side == 1 else o[j], 1.0)]; step = step_usd / mu; done = False
        for k in range(j, n):
            adv_px = l[k] if side == 1 else h[k] + sp[k]; fav_px = h[k] if side == 1 else l[k] + sp[k]
            # add levels while price runs against
            while True:
                last = pos[-1][0]; nxt = last - side * step
                need = sum(lots for _, lots in pos + [(0, pos[-1][1] * mult_lot)]) * MARGIN01(sym, c[k])
                if ((side == 1 and adv_px <= nxt) or (side == -1 and adv_px >= nxt)) and need <= eq + sum(((nxt - e) * side) * lots * mu for e, lots in pos):
                    pos.append((nxt, pos[-1][1] * mult_lot))
                else: break
            fl_adv = sum(((adv_px - e) * side) * lots * mu for e, lots in pos)
            worst = min(worst, fl_adv)
            used = sum(lots for _, lots in pos) * MARGIN01(sym, c[k])
            if eq + fl_adv <= 0.2 * used:   # broker stop-out (~20% margin level)
                pnl -= eq; blows += 1; first = first if first is not None else (m1.time.iat[k] - m1.time.iat[60]).total_seconds() / 86400; eq = acct; lvls.append(len(pos)); maxlvl = max(maxlvl, len(pos)); j = k + 1; done = True; break
            fl_fav = sum(((fav_px - e) * side) * lots * mu for e, lots in pos)
            if fl_fav >= target_usd and k > j:
                pnl += target_usd; eq += target_usd; wins += 1; maxlvl = max(maxlvl, len(pos)); lvls.append(len(pos)); j = k + 1; done = True; break
        if not done: break
    tot = wins + blows
    return dict(cycles=tot, win_pct=round(100 * wins / max(tot, 1), 2), blowups=blows, pnl_usd=round(pnl, 2), max_levels=maxlvl,
                max_lot=round(0.01 * mult_lot ** (maxlvl - 1), 2), days_to_first_blowup=round(first, 1) if first is not None else 99)

def stop_tp_scan(m1, pt, ents, tp_r_list, hold=180):
    o, h, l, c = (m1[k].to_numpy(float) for k in ("open", "high", "low", "close")); sp = m1.spread.to_numpy(float) * pt
    n = len(m1); out = {}
    for tpr in tp_r_list:
        R = []; busy = -1
        for j, side, sld, _ in ents:
            if j <= busy: continue
            e = o[j] + sp[j] if side == 1 else o[j]; stop = e - side * sld; tgt = e + side * tpr * sld; r = None
            for k in range(j, min(j + hold, n)):
                hh, ll = (h[k], l[k]) if side == 1 else (h[k] + sp[k], l[k] + sp[k])
                if (side == 1 and ll <= stop) or (side == -1 and hh >= stop): r = -1.0 if k == j else ((min(o[k], stop) - e) / sld if side == 1 else (e - max(o[k] + sp[k], stop)) / sld); break
                if (side == 1 and hh >= tgt) or (side == -1 and ll <= tgt): r = tpr; break
            if r is None:
                k = min(j + hold, n) - 1; r = ((c[k] - e) if side == 1 else (e - c[k] - sp[k])) / sld
            R.append(r); busy = k
        R = np.array(R)
        out[tpr] = dict(trades=len(R), win_pct=round(100 * (R > 0).mean(), 1), avg_R=round(R.mean(), 3),
                        total_R=round(R.sum(), 1), t=round(R.mean() / (R.std(ddof=1) / np.sqrt(len(R))), 2),
                        breakeven_win_pct=round(100 / (1 + tpr), 1))
    return out

if __name__ == "__main__":
    pd.set_option("display.width", 220)
    for sym in ["XAUUSD", "EURUSD", "USDJPY"]:
        m1, m5, pt = load(sym)
        print(f"\n===== {sym}  {m1.time.iloc[0]} .. {m1.time.iloc[-1]}")
        ents = donchian_entries(m1, m5, pt)
        for tgt in [0.5, 1.0]:
            rows = [single_nostop(sym, m1, pt, random_entries(s), tgt) for s in range(5)]
            print(f"A random entry, NO stop, close at +${tgt}:", pd.DataFrame(rows).mean(numeric_only=True).round(2).to_dict())
            ed = lambda n, E=ents: iter([(j, s) for j, s, *_ in E])
            print(f"B donchian entry, NO stop, close at +${tgt}:", single_nostop(sym, m1, pt, ed, tgt))
        for step in ([3.0, 6.0] if sym == "XAUUSD" else [0.0010 * mult(sym, m1.close.iloc[0]) * 1, 0.0020 * mult(sym, m1.close.iloc[0])] if sym == "EURUSD" else [0.10 * mult(sym, m1.close.iloc[0]), 0.20 * mult(sym, m1.close.iloc[0])]):
            rows = [grid_martingale(sym, m1, pt, step_usd=step, seed=s) for s in range(5)]
            print(f"C grid martingale step ${step:.2f}, close basket at +$0.50:", pd.DataFrame(rows).mean(numeric_only=True).round(2).to_dict())
        print("D donchian with real 2.5xATR stop, different take-profits:")
        print(pd.DataFrame(stop_tp_scan(m1, pt, ents, [0.05, 0.1, 0.25, 0.5, 1.0, 2.0])).T)
