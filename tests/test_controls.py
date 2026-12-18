import pytest

from scalpforge import controls as ctl
from scalpforge.config import Settings
from scalpforge.risk_guard import check_order


def S(**kw):
    s = Settings(trading_enabled=True, max_lot=0.05, max_positions=3, allowed_symbols=["XAUUSD"])
    for k, v in kw.items():
        setattr(s, k, v)
    return s


GOOD = {"lot": 0.02, "lot_cap": 0.03, "max_open": 2, "max_trades_day": 5, "tp_pips": 30}


def test_valid_settings():
    c = ctl.validate(GOOD, S())
    assert (c.lot, c.lot_cap, c.max_open, c.max_trades_day, c.tp_pips) == (0.02, 0.03, 2, 5, 30)


@pytest.mark.parametrize("change", [
    {"lot_cap": 0.06},          # above MAX_LOT in .env
    {"lot": 0.04},              # above the lot cap
    {"lot": 0},
    {"max_open": 4},            # above MAX_POSITIONS
    {"max_open": 0},
    {"max_trades_day": 0},
    {"max_trades_day": 101},
    {"tp_pips": -5},
    {"tp_pips": 0.5},
    {"lot": "abc"},
    {"lot": None},
])
def test_dashboard_cannot_exceed_hard_limits(change):
    with pytest.raises(ValueError):
        ctl.validate({**GOOD, **change}, S())


def test_absolute_lot_ceiling_even_if_env_is_huge():
    assert ctl.hard_limits(S(max_lot=50))["max_lot"] == ctl.ABSOLUTE_MAX_LOT


def test_saved_settings_clamped_when_env_lowered(tmp_path, monkeypatch):
    monkeypatch.setattr(ctl, "PATH", str(tmp_path / "c.json"))
    monkeypatch.setattr(ctl, "STATE_DIR", str(tmp_path))
    ctl.save(ctl.validate(GOOD, S()))
    c = ctl.load(S(max_lot=0.01, max_positions=1))
    assert c.lot_cap == 0.01 and c.lot == 0.01 and c.max_open == 1 and c.tp_pips == 30


def test_pip_sizes():
    assert ctl.pip_size("EURUSD", 0.00001) == 0.0001
    assert ctl.pip_size("USDJPY", 0.001) == 0.01
    assert ctl.pip_size("XAUUSD", 0.01) == 0.1
    assert ctl.pip_size("BTCUSD", 0.001) == 1.0


def guard(**kw):
    args = dict(symbol="XAUUSD", action="BUY", lot=0.02, price=2000.0, stop_loss=1998.0, spread_points=30,
                point=0.01, account={"trade_mode": "DEMO", "balance": 1000, "equity": 1000}, open_positions=[],
                day_start_balance=1000, settings=S(), kill_on=False, controls=ctl.validate(GOOD, S()), trades_today=0)
    args.update(kw)
    return check_order(**args)


def test_guard_uses_dashboard_limits():
    assert guard()
    assert not guard(lot=0.04)                                            # over the dashboard cap
    assert not guard(trades_today=5)                                      # daily trade limit
    assert not guard(open_positions=[{"our_symbol": "EURUSD"}, {"our_symbol": "GBPUSD"}])   # max_open 2


def test_guard_still_refuses_real_accounts_and_missing_sl():
    assert not guard(account={"trade_mode": "REAL", "balance": 1000, "equity": 1000})
    assert not guard(stop_loss=None)


def test_risk_lot_sizes_by_stop_and_tick_value():
    from scalpforge.controls import risk_lot
    gold = {"tick_value": 17.74, "tick_size": 0.01, "volume_step": 0.01, "volume_min": 0.01}
    # R100,000 at 1% = R1,000; a $5 gold stop costs R8,870 per lot -> 0.11 lot (rounded down)
    lot, money = risk_lot(100000, 1.0, 5.0, gold, lot_cap=1.0)
    assert lot == 0.11 and money < 1000
    # capped by the lot cap
    assert risk_lot(100000, 1.0, 5.0, gold, lot_cap=0.05)[0] == 0.05
    # small account: even 0.01 lot risks more than 1% -> skip, never round up
    lot, money = risk_lot(1650, 1.0, 5.0, gold, lot_cap=1.0)
    assert lot is None and round(money) == 89


def test_risk_pct_is_validated():
    import pytest
    from scalpforge import controls as c
    from scalpforge.config import Settings
    s = Settings()
    s.max_lot, s.max_positions = 0.05, 2
    ok = {"lot": 0.01, "lot_cap": 0.01, "max_open": 1, "max_trades_day": 5, "tp_pips": 0, "risk_pct": 0.5}
    assert c.validate(ok, s).risk_pct == 0.5
    with pytest.raises(ValueError):
        c.validate({**ok, "risk_pct": 9}, s)
