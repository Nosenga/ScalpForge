from scalpforge import notifier


def test_disabled_without_token():
    n = notifier.Notifier("", "")
    assert not n.enabled
    n.send("x")          # no-op, never raises


def test_messages_are_tagged_and_escaped():
    n = notifier.Notifier("tok", "1")
    sent = []
    n._post = sent.append
    n.send(notifier.plain("🛑", "a <b> & c"))
    n.flush(2)
    assert sent and sent[0].startswith("⚡ <b>ScalpForge</b>")
    assert "&lt;b&gt;" in sent[0]


def test_token_never_in_error(monkeypatch):
    errs = []
    n = notifier.Notifier("SECRET123", "1", log=lambda k, m, **e: errs.append(m))
    def boom(text):
        raise RuntimeError("failed calling /botSECRET123/sendMessage")
    n._post = boom
    n.send("x")
    n.flush(2)
    assert errs and "SECRET123" not in errs[0]


def test_forgehub_header():
    from scalpforge import notifier
    assert notifier.header("warning") == "⚡ <b>ScalpForge</b> │ ⚠️ <b>WARNING</b>"
    assert notifier.header("signal", True).endswith("· ⚠️ <b>UNPROVEN</b>")
    n = notifier.Notifier("", "")
    n.send("x", kind="result")          # off without creds, and accepts a kind
