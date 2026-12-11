import numpy as np
import pandas as pd

from scalpforge import ml_filter


def _df(n, seed=3):
    rng = np.random.default_rng(seed)
    c = 2000 + np.cumsum(rng.normal(0, 0.5, n))
    o = np.r_[c[0], c[:-1]]
    return pd.DataFrame({"time": pd.date_range("2026-03-02", periods=n, freq="5min"), "open": o,
                         "high": np.maximum(o, c) + 0.3, "low": np.minimum(o, c) - 0.3, "close": c,
                         "volume": rng.integers(50, 500, n).astype(float), "spread": 30})


def test_features_do_not_look_ahead():
    df = _df(1500)
    full = ml_filter.features(df, 0.01)
    cut = ml_filter.features(df.iloc[:1000].reset_index(drop=True), 0.01)
    pd.testing.assert_frame_equal(full.iloc[:1000].reset_index(drop=True), cut, check_exact=False, rtol=1e-9)


def test_no_model_means_filter_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(ml_filter, "MODEL_PATH", str(tmp_path / "none.pkl"))
    assert ml_filter.load_live_model() is None


def test_failed_model_needs_experiment_flag(tmp_path, monkeypatch):
    import pickle
    path = tmp_path / "m.pkl"
    with open(path, "wb") as f:
        pickle.dump({"model": None, "threshold": 0.4, "features": [], "summary": {"passed": False}}, f)
    monkeypatch.setattr(ml_filter, "MODEL_PATH", str(path))
    assert ml_filter.load_live_model() is None
    assert ml_filter.load_live_model(allow_experiment=True) is not None
