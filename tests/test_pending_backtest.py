import pandas as pd
import pytest

from scalpforge import backtest as bt


def frame(rows, spread=0):
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"]).assign(spread=spread)


def run(rows, side, order, off=1.0, sl=2.0, tp=2.0, spread=0, **kw):
    df = frame(rows, spread)
    sig = pd.DataFrame({"signal": [side] + [0] * (len(df) - 1), "sl": sl, "tp": tp})
    return bt.run_pending(df, sig, 1.0, order, [off] * len(df), **kw)


FLAT = [100, 100.5, 99.5, 100]


@pytest.mark.parametrize("side,order,path", [
    (1, "limit", [[100, 100.2, 98.9, 99], [99, 101.5, 98.9, 101]]),      # filled 99, target 101
    (1, "stop", [[100, 101.2, 99.8, 101], [101, 103.1, 100.9, 103]]),    # filled 101, target 103
    (-1, "limit", [[100, 101.1, 99.8, 101], [101, 101.2, 98.5, 99]]),    # filled 101, target 99
    (-1, "stop", [[100, 100.2, 98.9, 99], [99, 99.2, 96.9, 97]]),        # filled 99, target 97
])
def test_all_four_order_types_fill_and_reach_target(side, order, path):
    tr, placed = run([FLAT] + path, side, order)
    assert placed == 1 and len(tr) == 1 and tr[0].reason == "tp" and tr[0].r == pytest.approx(1.0)


def test_unfilled_order_expires():
    tr, placed = run([FLAT] * 5 + [[100, 100.1, 90, 91]], 1, "limit", expiry=3)
    assert placed == 1 and tr == []


def test_buy_stop_triggers_on_the_ask_and_pays_slippage():
    rows = [FLAT, [100, 100.4, 99.9, 100.2], [100.2, 101.0, 100.15, 101]]      # ask = bid + 1
    tr, _ = run(rows, 1, "stop", spread=1, slip=0.1, sl=2.0, tp=5.0)
    assert len(tr) == 1 and tr[0].reason == "time"
    # order at ask 101 + 1 = 102, hit by the ask high 102.0, filled 102.1, closed at bid 101 - 0.1
    assert tr[0].r == pytest.approx((100.9 - 102.1) / 2)


def test_limit_target_inside_the_fill_candle_is_not_counted():
    tr, _ = run([FLAT, [100, 102, 98.9, 99], [99, 99.5, 96.5, 97]], 1, "limit")
    assert tr[0].reason == "sl" and tr[0].r == pytest.approx(-1.0)
