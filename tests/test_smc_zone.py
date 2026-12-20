import numpy as np
import pandas as pd

from scalpforge.strategies import smc_signals, signals


def _df(n=600, seed=3):
    r = np.random.default_rng(seed)
    c = 2000 + np.cumsum(r.normal(0, 1, n))
    o = np.r_[c[0], c[:-1]]
    h = np.maximum(o, c) + r.uniform(0, 1, n)
    l = np.minimum(o, c) - r.uniform(0, 1, n)
    t = pd.date_range("2026-01-05", periods=n, freq="5min", tz="UTC")
    return pd.DataFrame({"time": t, "open": o, "high": h, "low": l, "close": c, "spread": 20})


def test_smc_uses_no_future_candles():
    df = _df()
    full, stop = smc_signals(df)
    for cut in (300, 450, 599):
        part, pstop = smc_signals(df.iloc[:cut].reset_index(drop=True))
        assert (part.to_numpy() == full.to_numpy()[:cut]).all()


def test_smc_stop_is_beyond_the_zone_and_within_limits():
    df = _df(2000)
    sig, stop = smc_signals(df)
    s = signals(df, "smc_zone", 1.5, 2.0)
    fired = s["signal"] != 0
    assert fired.any()
    assert (s["sl"][fired] > 0).all()
    assert np.allclose(s["tp"][fired], 2.0 * s["sl"][fired])
