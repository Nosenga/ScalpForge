"""Blues Chaser inside ScalpForge: settings validation, on/off gating, closing the basket. No MT5 needed."""
import pytest

from scalpforge import blues
from scalpforge.config import Settings


def S(**kw):
    base = dict(trading_enabled=True, allowed_symbols=["XAUUSD", "EURUSD"], max_lot=0.05)
    base.update(kw)
    return Settings(**base)


class FakeTG:
    def __init__(self):
        self.sent = []

    def send(self, m, **kw):
        self.sent.append(m)


class FakeBot:
    def __init__(self, s=None):
        self.settings = s or S()
        self.running = True
        self.controls = None
        self.tg = FakeTG()
        self.events = []

    def log(self, kind, msg, **extra):
        self.events.append((kind, msg, extra))

    def live_stats(self):
        return {}


@pytest.fixture(autouse=True)
def tmp_state(tmp_path, monkeypatch):
    monkeypatch.setattr(blues, "PATH", str(tmp_path / "blues.json"))
    monkeypatch.setattr(blues, "STATE_DIR", str(tmp_path))
    monkeypatch.setattr(blues, "kill_switch_on", lambda: False)


GOOD = {"enabled": True, "symbol": "xauusd", "volume": 0.01, "target": 0.5, "stop": 5, "basket": 3}


def test_off_by_default():
    assert blues.load(S()).enabled is False


def test_validate_good_and_saved_roundtrip():
    c = blues.validate(GOOD, S())
    assert c.symbol == "XAUUSD" and c.basket == 3
    blues.save(c)
    assert blues.load(S()) == c


@pytest.mark.parametrize("change", [{"symbol": "BTCUSD"}, {"volume": 0.1}, {"volume": 0}, {"target": 0},
                                    {"stop": 0.4}, {"stop": 1000}, {"basket": 0}, {"basket": 11},
                                    {"basket": 2.5}, {"enabled": "yes"}, {"target": "abc"}])
def test_validate_refuses(change):
    with pytest.raises(ValueError):
        blues.validate({**GOOD, **change}, S())


@pytest.mark.parametrize("bot_kw,env_kw,kill,state", [
    ({"running": False}, {}, False, "paused: bot stopped"),
    ({}, {"trading_enabled": False}, False, "paused: trading off (TRADING_ENABLED=false)"),
    ({}, {}, True, "paused: kill switch on"),
])
def test_does_nothing_unless_allowed(monkeypatch, bot_kw, env_kw, kill, state):
    monkeypatch.setattr(blues, "kill_switch_on", lambda: kill)
    bot = FakeBot(S(**env_kw))
    for k, v in bot_kw.items():
        setattr(bot, k, v)
    r = blues.BluesRunner(bot)
    r.cfg = blues.validate(GOOD, bot.settings)
    r.step()                                     # would raise if it touched MT5
    assert r.state == state and r.engine is None


def test_switching_off_closes_only_blues_trades(monkeypatch):
    pos = [{"ticket": 1, "comment": "BluesChaser"}, {"ticket": 2, "comment": "SF DONCH M5"}]
    closed = []
    monkeypatch.setattr(blues.mt5_link, "positions", lambda s: pos)
    monkeypatch.setattr(blues.mt5_link, "close_position", lambda p, s, c: closed.append(p["ticket"]) or True)
    bot = FakeBot()
    r = blues.BluesRunner(bot)
    r.set(blues.validate(GOOD, bot.settings))
    assert closed == []
    r.set(blues.validate({**GOOD, "enabled": False}, bot.settings))
    assert closed == [1]
    assert blues.load(bot.settings).enabled is False


def test_repeated_refusals_logged_once():
    bot = FakeBot()
    r = blues.BluesRunner(bot)
    for _ in range(5):
        r._log("refused", "Blues Chaser: REFUSED", reason="Trading is off")
    assert len(bot.events) == 1
