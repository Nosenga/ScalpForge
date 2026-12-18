"""
Does a US dollar / US yields bias filter improve the existing setups on gold, silver and NAS100?

Free data from the same HFM demo: USDIndex (the dollar index future) and US10YR.F (the US
10-year Treasury note future; its PRICE falls when yields rise). Both as M5 candles.

Bias at each signal, from the last CLOSED M5 candle of the filter symbol (no look-ahead):
- "dxy":    dollar index above its EMA50 and EMA50 rising over 12 candles = dollar strong
- "yields": 10-year note price below its EMA50 and EMA50 falling = yields rising
- "both":   both agree
Dollar strong / yields rising is treated as bearish for gold, silver and NAS100, so only
SELL signals are kept; dollar weak / yields falling keeps only BUY signals; no bias keeps none
(strict) for the filtered run.

Each strategy is run walk-forward (scalpforge.walkforward: 6 windows, tune on 2, test on the
next, full costs) without the filter and with each filter, the filter applied in both the
tuning and the test windows.

Run from the ScalpForge folder:  .venv\\Scripts\\python.exe reports\\scripts\\dxy_filter.py
"""
import os
import sys
import time

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))
from scalpforge import costs as costs_mod  # noqa: E402
from scalpforge import mt5_link  # noqa: E402
from scalpforge import walkforward as wf  # noqa: E402
from scalpforge.config import REPORTS_DIR, Settings  # noqa: E402
from scalpforge.research import load  # noqa: E402
from scalpforge.strategies import STRATEGIES, ema  # noqa: E402
from scalpforge import strategies as strat_mod  # noqa: E402

TARGETS = ["XAUUSD", "XAGUSD", "USA100", "US100.F"]


def bias_series(s):
    out = {}
    for name in ("USDIndex", "US10YR.F"):
        s.symbol_map[name.upper()] = name
        df, _ = load(name.upper(), "M5", s, refresh=True)
        e = ema(df["close"], 50)
        if name == "USDIndex":
            b = np.where((df["close"] > e) & (e > e.shift(12)), -1, np.where((df["close"] < e) & (e < e.shift(12)), 1, 0))
        else:   # note price down = yields up = bearish for metals and NAS
            b = np.where((df["close"] < e) & (e < e.shift(12)), -1, np.where((df["close"] > e) & (e > e.shift(12)), 1, 0))
        # usable from the NEXT candle's open (the candle must have closed)
        out[name] = pd.DataFrame({"time": df["time"] + pd.Timedelta(minutes=5), "b": b})
        time.sleep(1)
    return out


def aligned(df, bias, kind):
    def one(name):
        m = pd.merge_asof(df[["time"]], bias[name].sort_values("time"), on="time", direction="backward",
                          tolerance=pd.Timedelta(minutes=30))
        return m["b"].fillna(0).to_numpy()
    if kind == "dxy":
        return one("USDIndex")
    if kind == "yields":
        return one("US10YR.F")
    a, b = one("USDIndex"), one("US10YR.F")
    return np.where(a == b, a, 0)


def main():
    s = costs_mod.settings_with_extra(Settings.load())
    mt5_link.configure(s)
    bias = bias_series(s)
    cm = costs_mod.load()
    orig = strat_mod.signals
    rows = []
    for symbol in TARGETS:
        for tf in ["M1", "M5"]:
            df, point = load(symbol, tf, s, False)
            cost = wf.cost_kwargs(df, symbol, cm)
            for kind in ["none", "dxy", "yields", "both"]:
                if kind != "none":
                    df["bias"] = aligned(df, bias, kind)

                def filtered(d, name, sl_atr, rr, session="all", _k=kind):
                    sig = orig(d, name, sl_atr, rr, session)
                    if _k != "none":
                        b = d["bias"].to_numpy()
                        sig["signal"] = np.where(sig["signal"].to_numpy() == b, sig["signal"].to_numpy(), 0)
                    return sig
                wf.signals = filtered
                for strategy in STRATEGIES:
                    allr, st, gr, folds = wf.walk(df, point, strategy, tf, cost)
                    row = wf.summarize(strategy, symbol, tf, allr, st, gr, folds)
                    row["filter"] = kind
                    rows.append(row)
                    print(symbol, tf, strategy, kind, row["oos_trades"], row["avg_r"], row["ci_low"],
                          row["windows_positive"], "PASS" if row["pass"] else "", flush=True)
    wf.signals = orig
    pd.DataFrame(rows).to_csv(os.path.join(REPORTS_DIR, "dxy_filter.csv"), index=False)


if __name__ == "__main__":
    main()
