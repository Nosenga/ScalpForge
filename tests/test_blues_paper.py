"""Modified Blues Chaser: two R500 paper accounts, never an order."""
from types import SimpleNamespace as NS

import pytest

from scalpforge import blues_paper as bp
from scalpforge import strategy_select as ss


@pytest.fixture
def p(tmp_path, monkeypatch):
    monkeypatch.setattr(bp, "PATH", str(tmp_path / "bp.json"))
    monkeypatch.setattr(bp, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(bp.mt5_link, "place_order", lambda *a, **k: pytest.fail("sent an order"))
    x = bp.BluesPaper(NS(running=True, settings=None, log=lambda *a, **k: None), rng=NS(choice=lambda o: -1))
    x.slip = 0.1
    return x


def q(bid):
    return {"bid": bid, "ask": bid + 0.3}


def test_band_side_bets_on_the_snapback():
    flat = [100 + (i % 2) * 0.1 for i in range(19)]
    assert bp.band_side(flat + [98]) == 1 and bp.band_side(flat + [102]) == -1 and bp.band_side(flat + [100]) == 0


def test_costs_target_and_stop(p):
    p._open("bands", 1, q(100), 18.0)                       # ask 100.3 + 0.1 slippage
    a = p.accounts["bands"]
    assert a["open"]["entry"] == 100.4 and a["open"]["tp"] == 100.9 and a["open"]["sl"] == 95.4
    p._watch(q(100.8), 1)
    assert a["open"]
    p._watch(q(101.5), 2)                                    # fills at the target, not at the better price
    assert a["balance"] == 509.0 and a["wins"] == 1
    p._open("bands", 1, q(100), 18.0)
    p._watch(q(95.0), 3)                                     # gapped through: 95.0 - 0.1 slippage
    assert a["balance"] == pytest.approx(509 - 5.5 * 18) and a["trades"] == 2


def test_blown_account_is_counted_and_restarts(p):
    a = p.accounts["coin"]
    a["balance"] = 80.0
    p._open("coin", -1, q(100), 18.0)
    assert a["blown"] == 1 and a["balance"] == 500.0 and a["open"]["side"] == -1


def test_trade_is_void_after_a_gap_and_state_survives_a_restart(p):
    p._open("bands", 1, q(100), 18.0)
    p.seen = 1000.0
    p._save()
    again = bp.BluesPaper(p.bot)
    assert again.accounts["bands"]["open"]["entry"] == 100.4
    again._watch(q(80), 5000.0)
    a = again.accounts["bands"]
    assert a["open"] is None and a["void"] == 1 and a["balance"] == 500.0 and a["trades"] == 0


def test_verdict_needs_200_trades(p):
    assert "Too early" in p.status()["verdict"]
    for k, m in (("bands", -0.1), ("coin", -0.1)):
        p.accounts[k].update(trades=400, sum_r=400 * m, sum_r2=400 * 0.2)
    assert "No edge" in p.status()["verdict"]
    p.accounts["bands"].update(sum_r=400 * 0.2, sum_r2=400 * 0.2)
    assert "make money" in p.status()["verdict"]


def test_m15_can_be_watched_but_not_traded():
    assert ss.parse("band_snap:XAUUSD:M15")
    with pytest.raises(ValueError):
        ss.validate(["rsi2_trend:XAUUSD:M15"], NS(allowed_symbols=["XAUUSD"]))


def test_keep_awake_respects_opt_out(monkeypatch):
    from scalpforge import keep_awake
    monkeypatch.setenv("SCALPFORGE_ALLOW_SLEEP", "1")
    assert keep_awake.hold() is False and keep_awake.release() is False
