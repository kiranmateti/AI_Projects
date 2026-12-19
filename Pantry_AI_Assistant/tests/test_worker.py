from app.channels.whatsapp.parser import parse_webhook
from app.worker import tasks
from tests.payloads import text_message_payload


class FakeSession:
    def __init__(self):
        self.committed = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def commit(self):
        self.committed = True


def run(monkeypatch, already_processed=False, send_fails=False):
    session = FakeSession()
    sent = []

    def fake_deliver(outbound):
        if send_fails:
            raise RuntimeError("WhatsApp is down")
        sent.append(outbound)

    monkeypatch.setattr(tasks, "new_session", lambda: session)
    monkeypatch.setattr(tasks, "claim_message", lambda s, m: not already_processed)
    monkeypatch.setattr(tasks, "deliver", fake_deliver)
    [msg] = parse_webhook(text_message_payload())
    try:
        tasks.process_inbound(msg.to_dict())
    except RuntimeError:
        pass
    return session, sent


def test_replies_to_sender_from_receiving_number(monkeypatch):
    session, sent = run(monkeypatch)
    [out] = sent
    assert out.recipient_id == "919800000021"
    assert out.channel_account == "111"
    assert session.committed


def test_already_processed_message_is_skipped(monkeypatch):
    session, sent = run(monkeypatch, already_processed=True)
    assert sent == [] and not session.committed


def test_failed_send_is_not_committed_so_retry_can_run(monkeypatch):
    session, _ = run(monkeypatch, send_fails=True)
    assert not session.committed
