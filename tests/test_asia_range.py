"""Asian-range breakout (watch-only gold forward test)."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from scalpforge.strategies import EXTRA_STRATEGIES, asia_range, signals
from scalpforge import strategy_select as ss


def frame(break_at_ny="04:00", side=1, start="2026-12-15 23:00"):
    """M5 candles from 18:00 NY (23:00 UTC, winter) for a day: Asia range 100-102, then a break."""
    t = pd.date_range(start, periods=24 * 12, freq="5min")
    ny = t.tz_localize("UTC").tz_convert("America/New_York")
    c = np.full(len(t), 101.0)
    hit = np.flatnonzero(ny.strftime("%H:%M") == break_at_ny)[0]
    c[hit:] = 103.0 if side == 1 else 99.0
    df = pd.DataFrame({"time": t, "open": c, "high": c + 0.0, "low": c - 0.0, "close": c, "volume": 1, "spread": 30})
    asia = (ny.hour >= 19) | (ny.hour < 3)
    df.loc[asia, "high"] = 102.0
    df.loc[asia, "low"] = 100.0
    return df, hit


def test_first_close_beyond_range_buys_with_mid_range_stop_and_3r():
    df, hit = frame("04:00", 1)
    sig, tp, sl = asia_range(df)
    assert list(np.flatnonzero(sig.to_numpy())) == [hit]          # one signal a day, the first break
    assert sig.iat[hit] == 1 and sl.iat[hit] == 2.0 and tp.iat[hit] == 6.0   # 103 - mid 101; 3R


def test_sell_below_range_and_no_signal_after_11_ny():
    df, hit = frame("05:00", -1)
    sig, _, sl = asia_range(df)
    assert sig.iat[hit] == -1 and sl.iat[hit] == 2.0
    late, _ = frame("11:30", 1)
    assert asia_range(late)[0].abs().sum() == 0


def test_registered_and_pickable_as_watch_only():
    assert "asia_range" in EXTRA_STRATEGIES
    assert ss.parse("asia_range:xauusd:m5") == ("asia_range", "XAUUSD", "M5")
