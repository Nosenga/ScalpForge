"""NY open sweep: structural stop, New York hours, accepted as a job name."""
import numpy as np
import pandas as pd

from scalpforge import strategy_select as ss
from scalpforge.strategies import signals


def _day():
    # 2026-12-14..16 (New York winter, UTC-5): flat 100-101, then on the 16th at 09:45 NY a spike to 103
    # above yesterday's high (101) and a close back at 100.2 below the 5 candles before it.
    t = pd.date_range("2026-12-14 00:00", "2026-12-16 23:55", freq="5min")
    df = pd.DataFrame({"time": t, "open": 100.5, "high": 101.0, "low": 100.0, "close": 100.5, "volume": 1, "spread": 10})
    spike = df.index[df.time == pd.Timestamp("2026-12-16 14:45")][0]      # 09:45 New York
    df.loc[spike, ["high", "close"]] = [103.0, 102.5]
    df.loc[spike + 1, ["open", "high", "low", "close"]] = [102.5, 102.6, 99.5, 99.8]
    return df, spike


def test_sweep_sells_after_spike_and_close_back_with_stop_beyond_the_spike():
    df, spike = _day()
    sig = signals(df, "ny_sweep", 1.5, 1.5)
    hits = np.flatnonzero(sig["signal"].to_numpy() != 0)
    assert list(hits) == [spike + 1]
    row = sig.iloc[spike + 1]
    assert row["signal"] == -1
    assert row["sl"] > 103.0 - 99.8               # beyond the spike high (+0.1 ATR)
    assert abs(row["tp"] - 1.5 * row["sl"]) < 1e-9


def test_no_signal_outside_new_york_open():
    df, spike = _day()
    df["time"] = df["time"] + pd.Timedelta(hours=3)   # spike now at 12:45 New York
    assert (signals(df, "ny_sweep", 1.5, 1.5)["signal"] == 0).all()


def test_ny_sweep_is_a_valid_job():
    assert ss.parse("ny_sweep:USA100:M5") == ("ny_sweep", "USA100", "M5")
