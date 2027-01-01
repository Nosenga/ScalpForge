from scalpforge import keep_awake


def test_keep_awake_respects_opt_out(monkeypatch):
    monkeypatch.setenv("SCALPFORGE_ALLOW_SLEEP", "1")
    assert keep_awake.hold() is False and keep_awake.release() is False
