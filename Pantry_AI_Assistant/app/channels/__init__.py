"""Channel adapters. Core code calls deliver(); each channel formats and sends its own way."""

from app.core.messages import OutboundMessage


def deliver(message: OutboundMessage) -> None:
    if message.channel == "whatsapp":
        from app.channels.whatsapp.sender import send_reply

        send_reply(message)
        return
    raise ValueError(f"Unknown channel: {message.channel}")
