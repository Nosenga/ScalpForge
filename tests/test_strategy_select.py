import pytest

from scalpforge import strategy_select as ss
from scalpforge.bot import Bot
from scalpforge.config import Settings


def S(**kw):
    s = Settings(allowed_symbols=["XAUUSD", "BTCUSD"], strategies=["rsi2_trend:BTCUSD:M5"])
    for k, v in kw.items():
        setattr(s, k, v)
    return s


@pytest.fixture
def tmp_state(tmp_path, monkeypatch):
    monkeypatch.setattr(ss, "PATH", str(tmp_path / "strategies.json"))
    monkeypatch.setattr(ss, "STATE_DIR", str(tmp_path))
    return tmp_path


def test_validate_cleans_and_dedupes():
    assert ss.validate(["rsi2_trend:btcusd:m5", "rsi2_trend:BTCUSD:M5", "bb_revert:XAUUSD:M1"], S()) == \
        ["rsi2_trend:BTCUSD:M5", "bb_revert:XAUUSD:M1"]
    assert ss.validate([], S()) == []


@pytest.mark.parametrize("keys", [
    ["rsi2_trend:EURUSD:M5"],          # not in ALLOWED_SYMBOLS: hard limit
    ["made_up:XAUUSD:M5"],
    ["rsi2_trend:XAUUSD:H1"],
    ["rsi2_trend:XAUUSD"],
    ["rsi2_trend:XAU/USD:M5"],
    "rsi2_trend:XAUUSD:M5",            # not a list
])
def test_validate_rejects(keys):
    with pytest.raises(ValueError):
        ss.validate(keys, S())


def test_env_is_default_until_saved(tmp_state):
    assert ss.load(S()) == (["rsi2_trend:BTCUSD:M5"], ".env")
    ss.save(["bb_revert:XAUUSD:M5"])
    assert ss.load(S()) == (["bb_revert:XAUUSD:M5"], "dashboard")
    ss.save([])
    assert ss.load(S()) == ([], "dashboard")     # an empty saved list means "none", not "fall back to .env"


def test_saved_symbol_dropped_if_removed_from_allowed(tmp_state):
    ss.save(["bb_revert:XAUUSD:M5", "rsi2_trend:BTCUSD:M5"])
    assert ss.load(S(allowed_symbols=["BTCUSD"]))[0] == ["rsi2_trend:BTCUSD:M5"]


def test_catalog_lists_every_strategy_with_scores():
    cat = ss.catalog(["rsi2_trend:BTCUSD:M5", "rsi2_trend:XMRUSD:M5"], S())
    assert [c["name"] for c in cat] == ["ema_pullback", "bb_revert", "donchian_break", "rsi2_trend", "london_orb", "ma_cross",
                                     "donchian_touch"]
    rsi = next(c for c in cat if c["name"] == "rsi2_trend")
    keys = {c["key"]: c for c in rsi["combos"]}
    assert keys["rsi2_trend:BTCUSD:M5"]["enabled"] and keys["rsi2_trend:BTCUSD:M5"]["allowed"]
    assert keys["rsi2_trend:XMRUSD:M5"]["verdict"] == "no data"           # enabled but never backtested
    assert all(c["about"] for c in cat)


def test_verdicts():
    assert ss.verdict({"candidate": True}) == "passed"
    assert ss.verdict({"avg_r": 0.1, "trades": 10}) == "too few trades"
    assert ss.verdict({"avg_r": 0.01, "trades": 100}) == "break-even"
    assert ss.verdict({"avg_r": 0.2, "trades": 100}) == "positive, not proven"
    assert ss.verdict({"avg_r": -0.3, "trades": 100}) == "losing"


def test_time_exit_tf_read_from_order_comment():
    assert Bot._tf_from_comment("SF RSI2 M5") == "M5"
    assert Bot._tf_from_comment("SF EMAPB M1") == "M1"
    assert Bot._tf_from_comment("manual trade") is None
    assert Bot._tf_from_comment("") is None
