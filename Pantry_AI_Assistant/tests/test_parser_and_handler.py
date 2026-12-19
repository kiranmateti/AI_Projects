from app.channels.whatsapp.parser import parse_webhook
from app.core.handler import handle
from app.core.messages import InboundMessage
from tests.payloads import status_payload, text_message_payload


def test_parses_text_message():
    [msg] = parse_webhook(text_message_payload(body="hello"))
    assert msg.channel == "whatsapp"
    assert msg.sender_id == "919800000021"
    assert msg.channel_account == "111"
    assert msg.kind == "text" and msg.text == "hello"
    assert msg.sender_name == "Kiran M"
    assert msg.dedupe_key == "wa:wamid.TEST1"


def test_status_updates_are_ignored():
    assert parse_webhook(status_payload()) == []


def test_round_trip_through_queue_format():
    [msg] = parse_webhook(text_message_payload())
    assert InboundMessage.from_dict(msg.to_dict()) == msg


def test_greeting_uses_first_name():
    [msg] = parse_webhook(text_message_payload())
    [reply] = handle(msg)
    assert reply.text.startswith("Hi Kiran!")


def test_non_text_gets_polite_reply():
    msg = InboundMessage("whatsapp", "id", "1", "111", kind="audio")
    [reply] = handle(msg)
    assert "text messages" in reply.text
