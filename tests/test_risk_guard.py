from scalpforge.config import Settings
from scalpforge.risk_guard import check_order

DEMO = {"trade_mode": "DEMO", "balance": 1000.0, "equity": 1000.0}


def S(**kw):
    s = Settings(trading_enabled=True, max_lot=0.01, max_positions=2, max_daily_loss_pct=2.0,
                 max_spread_sl_frac=0.25, allowed_symbols=["EURUSD", "XAUUSD"])
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def check(**kw):
    args = dict(symbol="XAUUSD", action="BUY", lot=0.01, price=2000.0, stop_loss=1998.0,
                spread_points=30, point=0.01, account=DEMO, open_positions=[], day_start_balance=1000.0,
                settings=S(), kill_on=False)
    args.update(kw)
    return check_order(**args)


def test_ok():
    assert check().allowed


def test_kill_switch_blocks():
    d = check(kill_on=True)
    assert not d and "Kill switch" in d.reason


def test_trading_off_blocks():
    assert not check(settings=S(trading_enabled=False))


def test_real_account_refused():
    for mode in ("REAL", "CONTEST", "", "UNKNOWN"):
        d = check(account={**DEMO, "trade_mode": mode})
        assert not d and "DEMO" in d.reason


def test_symbol_allow_list():
    assert not check(symbol="GBPUSD")


def test_stop_loss_required_and_correct_side():
    assert not check(stop_loss=None)
    assert not check(stop_loss=0)
    assert not check(stop_loss=2001.0)                  # buy with stop above entry
    assert not check(action="SELL", stop_loss=1999.0)   # sell with stop below entry
    assert check(action="SELL", stop_loss=2002.0)


def test_lot_cap():
    assert not check(lot=0.02)
    assert not check(lot=0)


def test_max_positions_and_one_per_symbol():
    assert not check(open_positions=[{"our_symbol": "EURUSD"}, {"our_symbol": "GBPUSD"}])
    assert not check(open_positions=[{"our_symbol": "XAUUSD"}])
    assert check(open_positions=[{"our_symbol": "EURUSD"}])


def test_daily_loss_stop_trips_kill_switch():
    d = check(account={**DEMO, "equity": 979.0})        # -2.1%
    assert not d and d.trip_kill_switch
    assert check(account={**DEMO, "equity": 990.0})


def test_spread_filter_fraction_of_stop():
    # stop 200 pts; 25% = 50 pts
    assert check(spread_points=50)
    assert not check(spread_points=51)


def test_spread_cap_per_symbol():
    assert not check(spread_points=40, settings=S(max_spread_points={"XAUUSD": 35}))


def test_losing_trade_limit_off_by_default():
    assert check(losses_today=50)


def test_losing_trade_limit_counts_losses_and_open_trades():
    s = S(max_losing_trades_day=3, max_positions=3)
    assert check(settings=s, losses_today=2)
    d = check(settings=s, losses_today=3)
    assert not d and "losing-trade limit" in d.reason and not d.trip_kill_switch   # stops new trades, closes nothing
    # 2 losses + 1 still open could become 3 losses: no new trade
    assert not check(settings=s, losses_today=2, open_positions=[{"our_symbol": "EURUSD"}])
    assert check(settings=s, losses_today=1, open_positions=[{"our_symbol": "EURUSD"}])


def test_percent_stop_still_works_as_backstop():
    s = S(max_losing_trades_day=3, max_daily_loss_pct=40.0)
    d = check(settings=s, account={**DEMO, "equity": 590.0})      # -41%
    assert not d and d.trip_kill_switch
    assert check(settings=s, account={**DEMO, "equity": 980.0})    # -2%: no longer trips


def test_dashboard_can_switch_spread_checks_off_but_stop_is_still_required():
    from types import SimpleNamespace
    from scalpforge import risk_guard as rg
    from scalpforge.config import Settings
    s = Settings()
    s.trading_enabled, s.allowed_symbols = True, ["BTCUSD"]
    s.max_spread_points = {"BTCUSD": 100}
    acc = {"trade_mode": "DEMO", "equity": 1000.0, "balance": 1000.0}
    ctl = SimpleNamespace(lot_cap=0.01, max_open=3, max_trades_day=25, ignore_spread=False)
    args = dict(symbol="BTCUSD", action="BUY", lot=0.01, price=100000.0, stop_loss=99950.0, spread_points=39000,
                point=0.001, account=acc, open_positions=[], day_start_balance=1000.0, settings=s, kill_on=False)
    assert not rg.check_order(**args, controls=ctl).allowed
    ctl.ignore_spread = True
    assert rg.check_order(**args, controls=ctl).allowed
    assert not rg.check_order(**{**args, "stop_loss": 100000.0}, controls=ctl).allowed
