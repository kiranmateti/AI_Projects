"""Turns a WhatsApp Cloud API webhook payload into channel-neutral InboundMessages."""

from datetime import datetime, timezone

from app.core.messages import InboundMessage


def parse_webhook(payload: dict) -> list[InboundMessage]:
    messages: list[InboundMessage] = []
    for entry in payload.get("entry", []):
        for change in entry.get("changes", []):
            value = change.get("value", {})
            phone_number_id = value.get("metadata", {}).get("phone_number_id", "")
            names = {
                c.get("wa_id"): c.get("profile", {}).get("name")
                for c in value.get("contacts", [])
            }
            # Delivery and read receipts arrive as "statuses" and are ignored here.
            for msg in value.get("messages", []):
                kind = msg.get("type", "unknown")
                text = msg.get("text", {}).get("body") if kind == "text" else None
                timestamp = msg.get("timestamp")
                received_at = (
                    datetime.fromtimestamp(int(timestamp), tz=timezone.utc)
                    if timestamp
                    else datetime.now(timezone.utc)
                )
                messages.append(
                    InboundMessage(
                        channel="whatsapp",
                        message_id=msg["id"],
                        sender_id=msg["from"],
                        channel_account=phone_number_id,
                        kind=kind,
                        text=text,
                        sender_name=names.get(msg["from"]),
                        received_at=received_at,
                    )
                )
    return messages
