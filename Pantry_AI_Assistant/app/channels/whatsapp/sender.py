"""Formats a channel-neutral Reply for WhatsApp and sends it."""

from app.channels.whatsapp.client import send_text
from app.config import get_settings
from app.core.messages import OutboundMessage

MAX_TEXT_LENGTH = 4096  # WhatsApp text message limit


def format_reply(text: str) -> str:
    return text[:MAX_TEXT_LENGTH]


def send_reply(message: OutboundMessage) -> None:
    # Reply from the number that received the message; fall back to the default number.
    phone_number_id = message.channel_account or get_settings().whatsapp_phone_number_id
    send_text(phone_number_id, message.recipient_id, format_reply(message.reply.text))
