"""
Honest held-out test of every scalping strategy on MT5 M1 and M5 history.

    python -m scalpforge.research            # needs MT5 open; places NO orders

How it avoids fooling itself:
1. Each symbol/timeframe history is split by time: the OLDER 70% is for tuning,
   the NEWEST 30% is held out and never used to choose anything.
2. On the tuning part every variant (stop size, reward:risk, spread filter,
   session) is tried; the one with the best average R and 30+ trades is picked.
3. Only that pick is run on the held-out 30%. Every result is reported, good
   or bad, together with a fixed "default" variant that had no tuning at all.
4. The picks are rerun on the held-out data with spreads 1.5x wider, because
   the spread MT5 stores per candle can be lower than what you actually get.

A strategy is only called a CANDIDATE when, on the held-out data, it has 100+
trades, average R > 0, t >= 2, and stays positive with 1.5x spread.

Output: reports/backtest.md, reports/backtest.csv, reports/candidates.json
"""

import argparse
import csv
import itertools
import json
import math
import os
import time
from datetime import datetime, timezone

import pandas as pd

from . import backtest as bt
from . import costs as costs_mod
from . import mt5_link
from .config import REPORTS_DIR, STATE_DIR, Settings
from .strategies import STRATEGIES, signals

SYMBOLS = ["EURUSD", "GBPUSD", "USDJPY", "XAUUSD", "BTCUSD"]
TFS = ["M1", "M5"]
TUNE_SHARE = 0.70
MIN_TUNE_TRADES = 30
MAX_HOLD = {"M1": 60, "M5": 36, "M15": 32}          # 1 hour on M1, 3 hours on M5, 8 hours on M15 (watch-only)

GRID = {
    "sl_atr": [1.0, 1.5, 2.5],
    "rr": [1.0, 1.5, 2.0],
    "spread_frac": [1.0, 0.2, 0.1],      # 1.0 = no spread filter
    "session": ["all", "london_ny"],
}
DEFAULT = {"sl_atr": 1.5, "rr": 1.5, "spread_frac": 1.0, "session": "all"}


def variants(strategy: str):
    keys = list(GRID)
    seen = set()
    for combo in itertools.product(*GRID.values()):
        v = dict(zip(keys, combo))
        if strategy == "bb_revert":          # target is the middle band; rr unused
            v["rr"] = 1.0
        if strategy == "london_orb":         # already restricted to 07-10 UTC
            v["session"] = "all"
        k = tuple(sorted(v.items()))
        if k not in seen:
            seen.add(k)
            yield v


def label(v: dict) -> str:
    spr = "nofilter" if v["spread_frac"] >= 1 else f"spr<={v['spread_frac']:.0%}SL"
    return f"SL {v['sl_atr']}xATR, RR {v['rr']}, {spr}, {v['session']}"


def load(symbol: str, tf: str, s: Settings, refresh: bool) -> tuple:
    os.makedirs(os.path.join(STATE_DIR, "cache"), exist_ok=True)
    path = os.path.join(STATE_DIR, "cache", f"{symbol}_{tf}.pkl")
    if os.path.exists(path) and not refresh:
        df, point = pd.read_pickle(path)
        return df, point
    df = mt5_link.rates(symbol, tf, 99000, s)
    point = mt5_link.symbol_meta(symbol, s)["point"]
    pd.to_pickle((df, point), path)
    return df, point


WARMUP = 250            # candles of indicator history in front of every held-out slice


def cost_kwargs(df, symbol: str, cost_model: dict) -> dict:
    """Backtest cost arguments for one symbol: real spread factor, slippage, swap per rollover."""
    c = cost_model.get(symbol)
    if not c:
        return {}
    if "roll" not in df:
        df["roll"] = costs_mod.rollovers(df["time"], c.get("swap_3day", 3))
    return {"spread_factor": c["spread_factor"], "slip": c["slip"], "swap_long": c["swap_long"],
            "swap_short": c["swap_short"], "roll": df["roll"].to_numpy(float)}


def evaluate(df, point, strategy, v, tf, spread_mult=1.0, cost=None, first_signal=0):
    """cost: from cost_kwargs (None = spread only, as before). spread_mult=0 = no costs at all (gross)."""
    sig = signals(df, strategy, v["sl_atr"], v["rr"], v["session"])
    kw = dict(cost or {})
    if spread_mult == 0:
        kw = {}
    if "roll" in kw and len(kw["roll"]) != len(df):
        kw["roll"] = df["roll"].to_numpy(float)
    trades = bt.run(df, sig, point, max_hold=MAX_HOLD[tf], max_spread_frac=v["spread_frac"],
                    spread_mult=spread_mult, first_signal=first_signal, **kw)
    return bt.stats(trades)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true", help="download candles again from MT5")
    ap.add_argument("--symbols", default=",".join(SYMBOLS))
    args = ap.parse_args()

    s = costs_mod.settings_with_extra(Settings.load())
    mt5_link.configure(s)
    cost_model = costs_mod.load()
    t0 = time.time()
    rows = []
    for symbol in [x.strip().upper() for x in args.symbols.split(",") if x.strip()]:
        for tf in TFS:
            try:
                df, point = load(symbol, tf, s, args.refresh)
            except Exception as e:  # noqa: BLE001
                print(f"skip {symbol} {tf}: {e}")
                continue
            cost = cost_kwargs(df, symbol, cost_model)
            cut = int(len(df) * TUNE_SHARE)
            tune = df.iloc[:cut].reset_index(drop=True)
            test = df.iloc[cut - WARMUP:].reset_index(drop=True)   # warm-up candles: indicators only, no trades
            test_start = df["time"].iloc[cut]
            period = f"{test_start:%Y-%m-%d} to {df['time'].iloc[-1]:%Y-%m-%d}"
            tune_period = f"{df['time'].iloc[0]:%Y-%m-%d} to {df['time'].iloc[cut - 1]:%Y-%m-%d}"
            move = (df["close"].iloc[-1] / df["close"].iloc[cut] - 1) * 100
            med_spread = float(df["spread"].median())
            for strategy in STRATEGIES:
                best, best_v = None, None
                for v in variants(strategy):
                    st = evaluate(tune, point, strategy, v, tf, cost=cost)
                    if st["trades"] >= MIN_TUNE_TRADES and (best is None or st["avg_r"] > best["avg_r"]):
                        best, best_v = st, v
                if best_v is None:
                    best_v = dict(DEFAULT)
                    best = evaluate(tune, point, strategy, best_v, tf, cost=cost)
                    best_v["_note"] = "no variant reached 30 tuning trades"
                test_st = evaluate(test, point, strategy, best_v, tf, cost=cost, first_signal=WARMUP)
                stress = evaluate(test, point, strategy, best_v, tf, spread_mult=1.5, cost=cost, first_signal=WARMUP)
                dflt = evaluate(test, point, strategy, DEFAULT, tf, cost=cost, first_signal=WARMUP)
                gross = evaluate(test, point, strategy, best_v, tf, spread_mult=0.0, first_signal=WARMUP)
                candidate = (test_st["trades"] >= 100 and test_st["avg_r"] > 0 and test_st["t"] >= 2
                             and stress["avg_r"] > 0)
                rows.append({
                    "strategy": strategy, "symbol": symbol, "tf": tf,
                    "picked": label(best_v), "params": {k: v for k, v in best_v.items() if not k.startswith("_")},
                    "tune_period": tune_period, "tune_trades": best["trades"], "tune_avg_r": best["avg_r"],
                    "test_period": period, "median_spread_pts": med_spread, "market_move_pct": round(move, 1),
                    **{f"test_{k}": v for k, v in test_st.items()},
                    "gross_avg_r": gross["avg_r"], "gross_trades": gross["trades"],
                    "stress_avg_r": stress["avg_r"], "stress_total_r": stress["total_r"],
                    "default_trades": dflt["trades"], "default_avg_r": dflt["avg_r"],
                    "default_total_r": dflt["total_r"],
                    "candidate": candidate,
                })
                print(f"{symbol} {tf} {strategy:15s} tune {best['avg_r']:+.3f} ({best['trades']}) "
                      f"-> test {test_st['avg_r']:+.3f} ({test_st['trades']}) t {test_st['t']:+.2f} "
                      f"stress {stress['avg_r']:+.3f}  default {dflt['avg_r']:+.3f}"
                      f"{'  CANDIDATE' if candidate else ''}", flush=True)
    write_report(rows, time.time() - t0)


def _fmt(x):
    if isinstance(x, float):
        return "inf" if math.isinf(x) else f"{x:g}"
    return str(x)


def write_report(rows, secs):
    os.makedirs(REPORTS_DIR, exist_ok=True)
    cols = ["strategy", "symbol", "tf", "picked", "tune_avg_r", "test_period", "test_trades", "test_win_pct",
            "test_pf", "test_total_r", "test_avg_r", "test_t", "test_max_dd_r", "test_buy_r", "test_sell_r",
            "stress_avg_r", "gross_avg_r", "default_avg_r", "median_spread_pts", "market_move_pct", "candidate"]
    with open(os.path.join(REPORTS_DIR, "backtest.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols + ["params", "tune_period", "tune_trades", "stress_total_r",
                                                 "default_trades", "default_total_r"], extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow({**r, "params": json.dumps(r["params"])})

    cands = [r for r in rows if r["candidate"]]
    with open(os.path.join(REPORTS_DIR, "candidates.json"), "w", encoding="utf-8") as f:
        json.dump([{"key": f"{r['strategy']}:{r['symbol']}:{r['tf']}", "params": r["params"],
                    "test_trades": r["test_trades"], "test_avg_r": r["test_avg_r"], "test_t": r["test_t"]}
                   for r in cands], f, indent=2)

    n = len(rows)
    tot_trades = sum(r["test_trades"] for r in rows)
    tot_r = sum(r["test_total_r"] for r in rows)
    d_trades = sum(r["default_trades"] for r in rows)
    d_r = sum(r["default_total_r"] for r in rows)
    pos = sum(1 for r in rows if r["test_avg_r"] > 0 and r["tune_avg_r"] > 0 and r["test_trades"] >= 30)
    lines = [
        "# ScalpForge backtest (held-out, real spread)",
        "",
        f"Generated {datetime.now(timezone.utc):%Y-%m-%d %H:%M} UTC in {secs / 60:.1f} min by "
        "`python -m scalpforge.research`. No orders were placed.",
        "",
        "Method: MT5 bid candles (times converted to UTC candle by candle, summer time included). Costs: the "
        "candle's spread times the measured real-spread factor (MT5 stores the lowest spread of each candle), "
        "slippage on every market fill, swap at each rollover held, no commission on this account "
        "(`reports/cost_model.json`). BUY fills at next open + spread, SELL exits on the ask. Stop first if a candle touches both levels; gaps fill at the open. Max hold 60 "
        "candles on M1, 36 on M5. Each history is split by time: variants (stop, reward:risk, spread filter, "
        "session) are picked on the older 70% and judged only on the newest 30%. **Stress** reruns the pick "
        "with spreads 1.5x wider. **Gross** reruns it with zero spread: the edge before any cost, which no account type can beat. **Default** is one fixed variant (SL 1.5xATR, RR 1.5, no filter, all hours) "
        "with no tuning at all.",
        "",
        "How to read it: results in R (multiples of the amount risked). **t** is average R over its standard "
        f"error; {n} combinations were tested, so a few will reach t 2 by luck alone. A **candidate** needs "
        "100+ held-out trades, average R > 0, t >= 2, and a positive average under 1.5x spread.",
        "",
        "## Summary",
        "",
        f"- Tuned picks on held-out data: {tot_trades} trades, **{tot_r:+.1f}R** "
        f"({(tot_r / tot_trades if tot_trades else 0):+.3f}R per trade)",
        f"- Untuned default on held-out data: {d_trades} trades, **{d_r:+.1f}R** "
        f"({(d_r / d_trades if d_trades else 0):+.3f}R per trade)",
        f"- Positive in both tuning and test with 30+ test trades: **{pos} of {n}**",
        f"- Candidates (pass every bar above): **{len(cands)}**"
        + ("" if cands else " — nothing showed a reliable edge after costs"),
        "",
    ]
    if cands:
        lines += ["## Candidates", "", "| Strategy | Symbol | TF | Picked | Test trades | Test avg R | t | Stress avg R |",
                  "|---|---|---|---|---|---|---|---|"]
        for r in cands:
            lines.append(f"| {r['strategy']} | {r['symbol']} | {r['tf']} | {r['picked']} | {r['test_trades']} | "
                         f"{r['test_avg_r']:+.3f} | {r['test_t']} | {r['stress_avg_r']:+.3f} |")
        lines.append("")

    # by strategy and by symbol
    def group(key):
        out = {}
        for r in rows:
            g = out.setdefault(r[key], [0, 0.0, 0, 0.0])
            g[0] += r["test_trades"]; g[1] += r["test_total_r"]
            g[2] += r["default_trades"]; g[3] += r["default_total_r"]
        return out
    for key, title in (("strategy", "By strategy"), ("symbol", "By symbol"), ("tf", "By timeframe")):
        lines += [f"## {title} (held-out)", "", f"| {key.title()} | Tuned trades | Tuned total R | Tuned avg R | "
                  "Default trades | Default total R | Default avg R |", "|---|---|---|---|---|---|---|"]
        for k, (a, b, c, d) in group(key).items():
            lines.append(f"| {k} | {a} | {b:+.1f} | {(b / a if a else 0):+.3f} | {c} | {d:+.1f} | "
                         f"{(d / c if c else 0):+.3f} |")
        lines.append("")

    lines += ["## Every combination (sorted by held-out avg R)", "",
              "| Strategy | Symbol | TF | Picked on tuning | Tune avg R | Test period | Trades | Win % | PF | "
              "Total R | Avg R | t | Max DD R | Buy R / Sell R | Stress avg R | Gross avg R (no spread) | "
              "Default avg R | Med spread pts | Move % |",
              "|" + "---|" * 19]
    for r in sorted(rows, key=lambda r: r["test_avg_r"], reverse=True):
        lines.append(" | ".join(["", r["strategy"], r["symbol"], r["tf"], r["picked"], _fmt(r["tune_avg_r"]),
                                 r["test_period"], _fmt(r["test_trades"]), _fmt(r["test_win_pct"]),
                                 _fmt(r["test_pf"]), _fmt(r["test_total_r"]), _fmt(r["test_avg_r"]),
                                 _fmt(r["test_t"]), _fmt(r["test_max_dd_r"]),
                                 f"{_fmt(r['test_buy_r'])} / {_fmt(r['test_sell_r'])}", _fmt(r["stress_avg_r"]),
                                 _fmt(r["gross_avg_r"]), _fmt(r["default_avg_r"]), _fmt(r["median_spread_pts"]),
                                 _fmt(r["market_move_pct"]), ""]).strip())
    with open(os.path.join(REPORTS_DIR, "backtest.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"\nWrote reports/backtest.md ({len(cands)} candidates)")


if __name__ == "__main__":
    main()
