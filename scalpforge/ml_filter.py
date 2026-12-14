"""
ML filter ("meta-labeling") for ScalpForge. Free and local: scikit-learn.

The strategies still decide WHEN and WHICH WAY to trade. The model only
answers one question per signal: "is this one likely to win?", and the bot
skips signals it scores too low. It does not invent trades.

    python -m scalpforge.ml_filter          # train + held-out test; places NO orders

How it avoids fooling itself:
1. Signals from all five strategies on XAUUSD and BTCUSD M5 (default settings:
   SL 1.5xATR, RR 1.5) are each simulated on their own with the real spread;
   the label is "won" (R > 0).
2. Features use only candles up to the signal candle's close (tested: adding
   future candles does not change them).
3. Time split per symbol: train = oldest 50%, validation = next 20%,
   test = newest 30% (the same held-out window as reports/backtest.md).
   Training signals whose trade could still be open when validation starts
   are dropped (embargo), so no outcome leaks across the boundary.
4. The score threshold is chosen on validation only. The test set is used
   once, at the end.
5. On test, the filtered bot is compared with the plain bot (same signals, no
   filter) and with 200 RANDOM filters that skip the same share of signals.
   If the model is not better than most random skips, it learned nothing.
   Both run through the live risk guard's spread rule (spread <= 25% of stop).

It PASSES only if, on test: 100+ trades, average R > 0, t >= 2, better than
the plain bot, better than 95% of random filters, and still positive with
1.5x spread. The model is saved to state/ml_filter.pkl with its verdict. The bot
uses it when ML_FILTER=true and it passed, or, for a model that FAILED, only
when ML_FILTER_EXPERIMENT=true as well (a deliberate demo experiment).

Output: reports/ml_filter.md, reports/ml_filter.json
"""

import json
import os
import pickle
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from . import backtest as bt
from . import mt5_link
from .config import REPORTS_DIR, STATE_DIR, Settings
from .strategies import STRATEGIES, atr, ema, rsi, signals

SYMBOLS = ["XAUUSD", "BTCUSD"]
TF = "M5"
PARAMS = {"sl_atr": 1.5, "rr": 1.5, "session": "all"}
MAX_HOLD = 36
GUARD_SPREAD_FRAC = 0.25          # the live risk guard's MAX_SPREAD_SL_FRACTION
TRAIN, VALID = 0.50, 0.70         # split points (test = last 30%)
MODEL_PATH = os.path.join(STATE_DIR, "ml_filter.pkl")
STRAT_IDS = {name: i for i, name in enumerate(STRATEGIES)}
SYM_IDS = {s: i for i, s in enumerate(SYMBOLS)}


# ------------------------------------------------------------------ features

def features(df: pd.DataFrame, point: float) -> pd.DataFrame:
    """One row per candle, from that candle's close and earlier only."""
    c, h, l = df["close"], df["high"], df["low"]
    a = atr(df)
    a100 = atr(df, 100)
    e20, e50, e200 = ema(c, 20), ema(c, 50), ema(c, 200)
    mid, sd = c.rolling(20).mean(), c.rolling(20).std()
    vol = df["volume"].astype(float)
    t = df["time"]
    f = pd.DataFrame({
        "atr_pct": a / c * 100,
        "atr_ratio": a / a100,
        "spread_atr": df["spread"] * point / a,
        "hour": t.dt.hour,
        "dow": t.dt.day_of_week,
        "trend_20_50": (e20 - e50) / a,
        "trend_50_200": (e50 - e200) / a,
        "dist_200": (c - e200) / a,
        "slope_50": (e50 - e50.shift(10)) / a,
        "rsi14": rsi(c, 14),
        "rsi2": rsi(c, 2),
        "ret1": (c - c.shift(1)) / a,
        "ret5": (c - c.shift(5)) / a,
        "ret20": (c - c.shift(20)) / a,
        "bb_pos": (c - mid) / (2 * sd),
        "bb_width": 4 * sd / a,
        "range_pos": (c - l.rolling(20).min()) / (h.rolling(20).max() - l.rolling(20).min()),
        "vol_ratio": vol / vol.rolling(50).mean(),
        "body": (c - df["open"]) / a,
    }, index=df.index)
    return f.replace([np.inf, -np.inf], np.nan)


def signal_rows(df, point, symbol):
    """Every default-settings signal of every strategy, with features, side and outcome."""
    feats = features(df, point)
    out = []
    for name in STRATEGIES:
        sig = signals(df, name, PARAMS["sl_atr"], PARAMS["rr"], PARAMS["session"])
        trades = bt.run(df, sig, point, max_hold=MAX_HOLD, allow_overlap=True)
        for tr in trades:
            i = tr.i_signal
            row = feats.iloc[i].to_dict()
            row.update({"i": i, "exit": tr.i_exit, "time": df["time"].iloc[i], "strategy": name,
                        "strat_id": STRAT_IDS[name], "sym_id": SYM_IDS[symbol], "symbol": symbol,
                        "side": tr.side, "r": tr.r, "won": int(tr.r > 0),
                        "spread_sl": df["spread"].iloc[i] * point / sig["sl"].iloc[i]})
            out.append(row)
    return pd.DataFrame(out)


def feature_cols(frame):
    skip = {"i", "exit", "time", "strategy", "symbol", "r", "won"}
    return [c for c in frame.columns if c not in skip]


def make_model():
    from sklearn.ensemble import HistGradientBoostingClassifier
    return HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                          min_samples_leaf=80, l2_regularization=1.0, random_state=7)


# ------------------------------------------------------------------ evaluation

def seg_signals(df):
    return {name: signals(df, name, PARAMS["sl_atr"], PARAMS["rr"], PARAMS["session"]) for name in STRATEGIES}


def run_filtered(df, point, sigs, keep: dict, spread_mult=1.0):
    """Bot-like run (one trade at a time per strategy) taking only signals in keep[strategy]
    (a set of candle indexes; None = take all). Risk-guard spread rule applied."""
    trades = []
    for name in STRATEGIES:
        sig = sigs[name].copy()
        if keep is not None:
            mask = np.zeros(len(df), bool)
            mask[list(keep.get(name, ()))] = True
            sig["signal"] = sig["signal"].where(mask, 0)
        trades += bt.run(df, sig, point, max_hold=MAX_HOLD, max_spread_frac=GUARD_SPREAD_FRAC,
                         spread_mult=spread_mult)
    return trades


def keep_sets(rows, take_mask):
    out = {}
    for name, i in rows.loc[take_mask, ["strategy", "i"]].itertuples(index=False):
        out.setdefault(name, set()).add(int(i))
    return out


def main():
    s = Settings.load()
    mt5_link.configure(s)
    t0 = time.time()
    data = {}
    for sym in SYMBOLS:
        path = os.path.join(STATE_DIR, "cache", f"{sym}_{TF}.pkl")
        if not os.path.exists(path):
            from .research import load
            load(sym, TF, s, False)
        df, point = pd.read_pickle(path)
        data[sym] = (df.reset_index(drop=True), point)

    # build the signal table and split it by time, per symbol
    parts = {"train": [], "valid": [], "test": []}
    windows = {}
    for sym, (df, point) in data.items():
        rows = signal_rows(df, point, sym)
        n = len(df)
        a, b = int(n * TRAIN), int(n * VALID)
        windows[sym] = (a, b, df["time"].iloc[a], df["time"].iloc[b], df["time"].iloc[-1])
        # embargo: a training trade must have EXITED before validation starts, etc.
        parts["train"].append(rows[(rows["i"] >= 210) & (rows["exit"] < a)])
        parts["valid"].append(rows[(rows["i"] >= a + MAX_HOLD) & (rows["exit"] < b)])
        parts["test"].append(rows[rows["i"] >= b + MAX_HOLD])
    tr, va, te = (pd.concat(parts[k], ignore_index=True) for k in ("train", "valid", "test"))
    cols = feature_cols(tr)

    model = make_model()
    model.fit(tr[cols], tr["won"])
    from sklearn.metrics import roc_auc_score
    auc = {k: round(float(roc_auc_score(d["won"], model.predict_proba(d[cols])[:, 1])), 3)
           for k, d in (("train", tr), ("valid", va), ("test", te))}

    # threshold: best validation total R under the bot rules, among quantiles keeping >= 15% of signals
    va["p"] = model.predict_proba(va[cols])[:, 1]
    te["p"] = model.predict_proba(te[cols])[:, 1]
    vsegs = {}
    for sym, (df, point) in data.items():
        a, b = windows[sym][0], windows[sym][1]
        seg = df.iloc[a - 250:b].reset_index(drop=True)
        vsegs[sym] = (seg, seg_signals(seg))
    best_thr, best_r = None, None
    for q in np.arange(0.0, 0.86, 0.05):
        thr = float(np.quantile(va["p"], q))
        tot = 0.0
        for sym, (df, point) in data.items():
            a = windows[sym][0]
            seg, sigs = vsegs[sym]
            sub = va[va["symbol"] == sym]
            ks = keep_sets(sub.assign(i=sub["i"] - (a - 250)), sub["p"] >= thr)
            tot += sum(t.r for t in run_filtered(seg, point, sigs, ks))
        if best_r is None or tot > best_r:
            best_thr, best_r = thr, tot
    take_share = float((va["p"] >= best_thr).mean())

    # held-out test, once
    rng = np.random.default_rng(11)
    res = {"plain": [], "ml": [], "ml_stress": [], "plain_stress": []}
    n_rand = 200
    rand_totals = np.zeros(n_rand)
    per_symbol = {}
    for sym, (df, point) in data.items():
        b = windows[sym][1]
        seg = df.iloc[b - 250:].reset_index(drop=True)
        sub = te[te["symbol"] == sym].copy()
        sub["i"] = sub["i"] - (b - 250)
        ks = keep_sets(sub, sub["p"] >= best_thr)
        sigs = seg_signals(seg)
        plain = run_filtered(seg, point, sigs, None)
        ml = run_filtered(seg, point, sigs, ks)
        res["plain"] += plain
        res["ml"] += ml
        res["ml_stress"] += run_filtered(seg, point, sigs, ks, spread_mult=1.5)
        res["plain_stress"] += run_filtered(seg, point, sigs, None, spread_mult=1.5)
        per_symbol[sym] = {"plain": bt.stats(plain), "ml": bt.stats(ml),
                           "test_period": f"{windows[sym][3]:%Y-%m-%d} to {windows[sym][4]:%Y-%m-%d}"}
        # random filters with the same take share
        for k in range(n_rand):
            m = rng.random(len(sub)) < take_share
            rand_totals[k] += sum(t.r for t in run_filtered(seg, point, sigs, keep_sets(sub, m)))

    st = {k: bt.stats(v) for k, v in res.items()}
    ml_total = st["ml"]["total_r"]
    beats_random = float((rand_totals < ml_total).mean())
    passed = bool(st["ml"]["trades"] >= 100 and st["ml"]["avg_r"] > 0 and st["ml"]["t"] >= 2
                  and st["ml"]["total_r"] > st["plain"]["total_r"] and beats_random >= 0.95
                  and st["ml_stress"]["avg_r"] > 0)

    summary = {
        "generated": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "passed": passed, "threshold": best_thr, "take_share_valid": round(take_share, 3),
        "auc": auc, "signals": {"train": len(tr), "valid": len(va), "test": len(te)},
        "test": st, "per_symbol": per_symbol, "beats_random_share": round(beats_random, 3),
        "random_median_total_r": round(float(np.median(rand_totals)), 1),
        "random_p95_total_r": round(float(np.quantile(rand_totals, 0.95)), 1),
        "params": PARAMS, "features": cols, "symbols": SYMBOLS, "tf": TF,
    }
    os.makedirs(REPORTS_DIR, exist_ok=True)
    with open(os.path.join(REPORTS_DIR, "ml_filter.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2, default=str)
    # The model is always saved, labelled with its verdict. The bot uses a model that
    # did not pass ONLY when ML_FILTER_EXPERIMENT=true (demo experiment, on purpose).
    os.makedirs(STATE_DIR, exist_ok=True)
    final = make_model().fit(pd.concat([tr, va])[cols], pd.concat([tr, va])["won"])
    with open(MODEL_PATH, "wb") as f:
        pickle.dump({"model": final, "threshold": best_thr, "features": cols, "summary": summary}, f)
    write_report(summary, time.time() - t0)
    print(json.dumps({k: summary[k] for k in ("passed", "auc", "beats_random_share")}, default=str))
    for k in ("plain", "ml", "plain_stress", "ml_stress"):
        print(k, st[k])


def write_report(sm, secs):
    st = sm["test"]

    def row(label, x):
        return (f"| {label} | {x['trades']} | {x['win_pct']} | {x['total_r']:+.1f} | {x['avg_r']:+.3f} | "
                f"{x['t']} | {x['max_dd_r']} |")
    L = [
        "# ScalpForge ML filter (held-out, real spread)", "",
        f"Generated {sm['generated']} in {secs / 60:.1f} min by `python -m scalpforge.ml_filter`. No orders were placed.", "",
        "A gradient-boosted classifier (scikit-learn) scores each strategy signal on XAUUSD and BTCUSD M5 and the "
        "bot skips low scores. Train = oldest 50% of each history, validation = next 20% (threshold chosen here), "
        "test = newest 30%, used once. Trades that overlap a boundary are dropped (embargo). Both bots go through "
        "the live spread rule (spread <= 25% of the stop).", "",
        f"## Verdict: {'PASSED' if sm['passed'] else 'DID NOT PASS'}", "",
        ("The filter beat the plain bot and random filters on held-out data. It may be switched on for DEMO with "
         "ML_FILTER=true." if sm["passed"] else
         "The filter did not clear every bar on held-out data. ML_FILTER=true alone is ignored; the bot uses this "
         "model only as a deliberate demo experiment with ML_FILTER_EXPERIMENT=true."), "",
        f"- Prediction quality (AUC, 0.5 = coin flip): train {sm['auc']['train']}, validation "
        f"{sm['auc']['valid']}, **test {sm['auc']['test']}**",
        f"- Signals: train {sm['signals']['train']}, validation {sm['signals']['valid']}, test {sm['signals']['test']}",
        f"- Threshold keeps about {sm['take_share_valid']:.0%} of signals",
        f"- Random filters skipping the same share: median {sm['random_median_total_r']:+.1f}R, 95th percentile "
        f"{sm['random_p95_total_r']:+.1f}R; the model beat **{sm['beats_random_share']:.0%}** of them", "",
        "## Held-out test, both symbols", "",
        "| Bot | Trades | Win % | Total R | Avg R | t | Max DD R |", "|---|---|---|---|---|---|---|",
        row("Plain (no filter)", st["plain"]), row("With ML filter", st["ml"]),
        row("Plain, 1.5x spread", st["plain_stress"]), row("ML, 1.5x spread", st["ml_stress"]), "",
        "## Per symbol (held-out)", "",
        "| Symbol | Test period | Plain trades | Plain avg R | ML trades | ML avg R | ML t |", "|---|---|---|---|---|---|---|",
    ]
    for sym, d in sm["per_symbol"].items():
        L.append(f"| {sym} | {d['test_period']} | {d['plain']['trades']} | {d['plain']['avg_r']:+.3f} | "
                 f"{d['ml']['trades']} | {d['ml']['avg_r']:+.3f} | {d['ml']['t']} |")
    L += ["", "Pass bar: 100+ test trades, average R > 0, t >= 2, more total R than the plain bot, better than 95% "
          "of random filters, and still positive with 1.5x spread.", ""]
    with open(os.path.join(REPORTS_DIR, "ml_filter.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(L))


# ------------------------------------------------------------------ live use

def load_live_model(allow_experiment: bool = False):
    """The saved model if it passed its held-out test, or (allow_experiment=True) even if it
    did not. None otherwise."""
    if not os.path.exists(MODEL_PATH):
        return None
    with open(MODEL_PATH, "rb") as f:
        m = pickle.load(f)
    if m.get("summary", {}).get("passed") or allow_experiment:
        return m
    return None


def score(m, df, point, symbol, strategy, side, sl_dist) -> float:
    f = features(df, point).iloc[[-1]].copy()
    f["strat_id"] = STRAT_IDS[strategy]
    f["sym_id"] = SYM_IDS.get(symbol, -1)
    f["side"] = side
    f["spread_sl"] = df["spread"].iloc[-1] * point / sl_dist
    return float(m["model"].predict_proba(f[m["features"]])[:, 1][0])


if __name__ == "__main__":
    main()
