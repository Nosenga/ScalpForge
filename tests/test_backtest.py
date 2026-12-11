import numpy as np
import pandas as pd

from scalpforge import backtest as bt
from scalpforge.strategies import STRATEGIES, signals

PT = 0.0001


def candles(rows, spread=0):
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close"])
    df["time"] = pd.date_range("2026-01-05 08:00", periods=len(df), freq="min")
    df["volume"] = 1
    df["spread"] = spread
    return df


def sig(n, at, side, sl, tp):
    s = pd.DataFrame({"signal": np.zeros(n, int), "sl": sl, "tp": tp})
    s.loc[at, "signal"] = side
    return s


def test_buy_hits_target_and_pays_spread():
    df = candles([[1.0, 1.0, 1.0, 1.0], [1.0, 1.0, 1.0, 1.0], [1.0, 1.0030, 1.0, 1.0]], spread=5)
    t = bt.run(df, sig(3, 0, 1, 0.0010, 0.0020), PT)
    assert len(t) == 1 and t[0].reason == "tp"
    # entry at ask 1.0005, target +0.0020 -> exactly +2R
    assert abs(t[0].r - 2.0) < 1e-9


def test_stop_wins_when_both_touched():
    df = candles([[1.0] * 4, [1.0, 1.0050, 0.9950, 1.0]])
    t = bt.run(df, sig(2, 0, 1, 0.0010, 0.0010), PT)
    assert t[0].reason == "sl" and abs(t[0].r + 1) < 1e-9


def test_sell_stop_is_hit_on_the_ask():
    # bid high 1.0008 + spread 3 pts = ask 1.0011 >= stop 1.0010
    df = candles([[1.0] * 4, [1.0, 1.0, 1.0, 1.0], [1.0, 1.0008, 1.0, 1.0]], spread=3)
    t = bt.run(df, sig(3, 0, -1, 0.0010, 0.0050), PT)
    assert t[0].reason == "sl"


def test_gap_through_stop_fills_at_open():
    df = candles([[1.0] * 4, [1.0, 1.0, 1.0, 1.0], [0.9970, 0.9975, 0.9960, 0.9970]])
    t = bt.run(df, sig(3, 0, 1, 0.0010, 0.0050), PT)
    assert t[0].reason == "sl" and abs(t[0].r + 3.0) < 1e-9


def test_time_exit():
    df = candles([[1.0] * 4] * 10)
    t = bt.run(df, sig(10, 0, 1, 0.0010, 0.0010), PT, max_hold=3)
    assert t[0].reason == "time" and t[0].i_exit == 3


def test_spread_filter_skips():
    df = candles([[1.0] * 4] * 5, spread=5)
    assert bt.run(df, sig(5, 0, 1, 0.0010, 0.0010), PT, max_spread_frac=0.2) == []


def test_random_walk_has_no_edge_without_spread():
    rng = np.random.default_rng(1)
    c = 1 + np.cumsum(rng.normal(0, 0.0002, 20000))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + 0.0001
    l = np.minimum(o, c) - 0.0001
    df = candles(np.c_[o, h, l, c])
    rs = []
    for name in STRATEGIES:
        t = bt.run(df, signals(df, name, 1.5, 1.5), PT)
        rs += [x.r for x in t]
    assert abs(np.mean(rs)) < 0.08


def test_signals_do_not_look_ahead():
    rng = np.random.default_rng(2)
    c = 1 + np.cumsum(rng.normal(0, 0.0002, 1500))
    o = np.r_[c[0], c[:-1]]
    df = candles(np.c_[o, np.maximum(o, c) + 1e-4, np.minimum(o, c) - 1e-4, c])
    for name in STRATEGIES:
        full = signals(df, name, 1.5, 1.5)["signal"]
        cut = signals(df.iloc[:1000].reset_index(drop=True), name, 1.5, 1.5)["signal"]
        assert (full.iloc[:1000].to_numpy() == cut.to_numpy()).all(), name
