"""Blues Chaser against a fake connector (no MT5 needed)."""
import itertools
import time

from strategies.blues_chaser import BluesChaserEngine


class FakeConnector:
    def __init__(self, max_open=99):
        self.open = {}
        self.max_open = max_open
        self.sent, self.closed = [], []
        self._ids = itertools.count(1000)
        self.bid, self.ask = 2300.00, 2300.30

    def get_tick(self, symbol):
        return {"bid": self.bid, "ask": self.ask, "time": 0}

    def send_order(self, symbol, direction, volume, sl_distance, tp_distance=None, comment=""):
        self.sent.append((symbol, direction, volume, sl_distance, tp_distance, comment))
        if len(self.open) >= self.max_open:
            return {"success": False, "reason": "Already open (max)"}
        t = next(self._ids)
        price = self.ask if direction == "BUY" else self.bid
        sl = price - sl_distance if direction == "BUY" else price + sl_distance
        self.open[t] = {"ticket": t, "action": direction, "entry": price, "lots": volume, "sl": sl,
                        "our_symbol": symbol, "comment": comment}
        return {"success": True, "ticket": t, "price": price, "lots": volume, "sl": sl, "tp": None}

    def open_positions(self, symbol=None, tag=None):
        return list(self.open.values())

    def close_position(self, ticket, comment=""):
        self.closed.append(ticket)
        return self.open.pop(ticket, None) is not None


def test_orders_carry_symbol_volume_and_stop():
    c = FakeConnector()
    bot = BluesChaserEngine(symbol="XAUUSD", max_basket_size=3, volume=0.02, connector=c)
    bot.manage_basket(c.get_tick("XAUUSD"))
    assert len(bot.basket) == 3 and len(c.open) == 3
    for sym, _d, vol, sl, tp, tag in c.sent:
        assert (sym, vol, sl, tp, tag) == ("XAUUSD", 0.02, 100.0, 0.5, "BluesChaser")   # TP sent to MT5


def test_harvest_closes_the_right_ticket_and_replaces_it():
    c = FakeConnector()
    bot = BluesChaserEngine(max_basket_size=1, connector=c, broker_tp=False)   # old way: close at market
    bot.manage_basket(c.get_tick("XAUUSD"))
    first = bot.basket[0]
    move = 1.0 if first["direction"] == "BUY" else -1.0
    c.bid, c.ask = c.bid + move, c.ask + move
    bot.manage_basket(c.get_tick("XAUUSD"))
    assert c.closed == [first["ticket"]]
    assert len(bot.basket) == 1 and bot.basket[0]["ticket"] != first["ticket"]


def test_refusal_does_not_loop_forever_and_pauses():
    c = FakeConnector(max_open=1)
    bot = BluesChaserEngine(max_basket_size=5, connector=c, retry_seconds=60)
    bot.manage_basket(c.get_tick("XAUUSD"))
    assert len(bot.basket) == 1 and len(c.sent) == 2       # one fill, one refusal, then stop
    bot.manage_basket(c.get_tick("XAUUSD"))
    assert len(c.sent) == 2                                 # paused: no new attempts


def test_broker_stop_is_noticed_and_restart_adopts_positions():
    c = FakeConnector()
    bot = BluesChaserEngine(max_basket_size=2, connector=c, retry_seconds=60)
    bot.manage_basket(c.get_tick("XAUUSD"))
    gone = bot.basket[0]["ticket"]
    del c.open[gone]                                        # MT5 stop loss hit
    bot.sync_with_broker()
    assert gone not in [t["ticket"] for t in bot.basket]
    again = BluesChaserEngine(max_basket_size=2, connector=c)
    assert {t["ticket"] for t in again.basket} == set(c.open)


def test_pnl_uses_bid_for_buys_and_ask_for_sells():
    p = {"bid": 2300.0, "ask": 2300.3}
    assert BluesChaserEngine.trade_pnl({"direction": "BUY", "entry_price": 2300.3}, p) < 0
    assert BluesChaserEngine.trade_pnl({"direction": "SELL", "entry_price": 2300.0}, p) < 0


def test_broker_take_profit_is_not_closed_at_market_and_is_replaced():
    c = FakeConnector()
    bot = BluesChaserEngine(max_basket_size=1, connector=c, retry_seconds=0)
    bot.manage_basket(c.get_tick("XAUUSD"))
    first = bot.basket[0]
    assert c.sent[0][4] == 0.5
    move = 1.0 if first["direction"] == "BUY" else -1.0
    c.bid, c.ask = c.bid + move, c.ask + move
    bot.manage_basket(c.get_tick("XAUUSD"))          # in profit, but MT5 has not filled the TP yet
    assert c.closed == [] and bot.basket[0]["ticket"] == first["ticket"]
    del c.open[first["ticket"]]                       # MT5 fills the take-profit
    bot.manage_basket(c.get_tick("XAUUSD"))
    assert c.closed == [] and len(bot.basket) == 1 and bot.basket[0]["ticket"] != first["ticket"]
