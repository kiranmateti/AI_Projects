"""Core message handling. Phase 0: a fixed greeting, to prove the full loop works."""

from app.core.messages import InboundMessage, Reply

GREETING = (
    "Hi{name}! I'm Pantry Assistant. I'm still being set up, so for now I can only say hello. "
    "Soon I'll help you keep track of your pantry, fridge and freezer and waste less food."
)

UNSUPPORTED = "Thanks! I can only read text messages for now. Photos and voice notes are coming soon."


def handle(message: InboundMessage) -> list[Reply]:
    if message.kind == "text":
        name = f" {message.sender_name.split()[0]}" if message.sender_name else ""
        return [Reply(GREETING.format(name=name))]
    return [Reply(UNSUPPORTED)]
