"""Channel-neutral message types. Core logic only ever sees these, never a WhatsApp payload."""

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone


@dataclass
class InboundMessage:
    channel: str  # "whatsapp" now; "app" later
    message_id: str  # unique per channel, e.g. the WhatsApp wamid
    sender_id: str  # the sender's id on that channel (WhatsApp: wa_id)
    channel_account: str  # which of our accounts received it (WhatsApp: phone number id)
    kind: str  # text, audio, image, interactive, ...
    text: str | None = None
    sender_name: str | None = None
    received_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def dedupe_key(self) -> str:
        """Message id prefixed by channel, e.g. wa:wamid.ABC (as in the design)."""
        prefix = {"whatsapp": "wa"}.get(self.channel, self.channel)
        return f"{prefix}:{self.message_id}"

    def to_dict(self) -> dict:
        data = asdict(self)
        data["received_at"] = self.received_at.isoformat()
        return data

    @classmethod
    def from_dict(cls, data: dict) -> "InboundMessage":
        data = dict(data)
        data["received_at"] = datetime.fromisoformat(data["received_at"])
        return cls(**data)


@dataclass
class Reply:
    """What core logic wants to say. Each channel adapter decides how to format it."""

    text: str


@dataclass
class OutboundMessage:
    channel: str
    recipient_id: str
    channel_account: str
    reply: Reply
