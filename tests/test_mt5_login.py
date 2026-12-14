"""Auto-login from .env, with a fake MetaTrader5 module (no terminal needed)."""
from types import SimpleNamespace

import pytest

from scalpforge import mt5_link as m
from scalpforge.config import Settings

SECRET = "pa55-word!"


class FakeMT5:
    def __init__(self, ok=True, account=123):
        self.ok, self.account, self.calls, self.up = ok, account, [], False

    def terminal_info(self):
        return SimpleNamespace() if self.up else None

    def initialize(self, *a, **kw):
        self.calls.append(("initialize", a, kw))
        self.up = self.ok
        return self.ok

    def login(self, login, password="", server=""):
        self.calls.append(("login", login, server))
        if self.ok:
            self.account = login
        return self.ok

    def account_info(self):
        return SimpleNamespace(login=self.account) if self.up else None

    def last_error(self):
        return (-6, f"Authorization failed for {SECRET}")   # worst case: an error that echoes the password


@pytest.fixture
def fake(monkeypatch):
    def make(**kw):
        f = FakeMT5(**kw)
        monkeypatch.setattr(m, "_mt5", f)
        monkeypatch.setattr(m, "last_login_error", "")
        monkeypatch.setattr(m, "_retry_at", 0.0)
        return f
    yield make
    m.configure(Settings())          # back to "attach to the open terminal"


def S(**kw):
    return Settings(mt5_login="5012345", mt5_password=SECRET, mt5_server="HFMarketsSC-Demo", **kw)


def test_password_not_in_repr():
    assert SECRET not in repr(S())


def test_partial_login_settings_refused():
    with pytest.raises(RuntimeError, match="all three"):
        m.configure(Settings(mt5_login="5012345"))
    with pytest.raises(RuntimeError, match="digits"):
        m.configure(Settings(mt5_login="abc", mt5_password="x", mt5_server="y"))


def test_logs_in_with_env_details(fake):
    f = fake(ok=True, account=5012345)
    m.configure(S(mt5_path=r"C:\MT5\terminal64.exe"))
    m.connect()
    name, args, kw = f.calls[0]
    assert name == "initialize" and args == (r"C:\MT5\terminal64.exe",)
    assert kw["login"] == 5012345 and kw["server"] == "HFMarketsSC-Demo" and kw["password"] == SECRET
    info = m.login_info()
    assert info == {"auto_login": True, "login": 5012345, "server": "HFMarketsSC-Demo", "error": ""}
    assert SECRET not in str(info)


def test_switches_account_if_terminal_is_on_another(fake):
    f = fake(ok=True, account=999)
    f.up = True
    m.configure(S())
    m.connect()
    assert ("login", 5012345, "HFMarketsSC-Demo") in f.calls
    m.connect()
    assert sum(c[0] == "login" for c in f.calls) == 1        # checked once, not every call


def test_failed_login_hides_password_and_backs_off(fake):
    f = fake(ok=False)
    m.configure(S())
    with pytest.raises(RuntimeError) as e:
        m.connect()
    assert SECRET not in str(e.value) and "***" in str(e.value)
    assert SECRET not in str(m.login_info())
    with pytest.raises(RuntimeError, match="Retrying"):
        m.connect()
    assert len(f.calls) == 1                                  # no second login attempt within 60 s


def test_no_login_settings_attaches_to_open_terminal(fake):
    f = fake(ok=True)
    m.configure(Settings())
    m.connect()
    assert f.calls == [("initialize", (), {})]
