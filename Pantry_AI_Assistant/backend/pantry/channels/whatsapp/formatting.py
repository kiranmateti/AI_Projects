"""How pantry data looks in a WhatsApp chat (*bold*, emoji, item numbers)."""
from __future__ import annotations

from datetime import date

from ...core.dates import describe_expiry
from ...core.db import Item, User

LOC_EMOJI = {"pantry": "🥫", "fridge": "🧊", "freezer": "❄️"}


def item_line(it: Item, user: User, today: date) -> str:
    qty = f" x{it.quantity:g}" if it.quantity and it.quantity != 1 else ""
    exp = describe_expiry(it.expiry, today, user.date_order, it.expiry_estimated)
    return f"#{it.num} *{it.name}*{qty} · {exp}"


def digest_text(user: User, today: date, expired: list[Item], soon: list[Item]) -> str:
    lines = ["☀️ *Good morning! Today's pantry check*"]
    if expired:
        lines += ["⚠️ Expired:"] + [item_line(i, user, today) for i in expired]
    if soon:
        lines += ["⏰ Use soon:"] + [item_line(i, user, today) for i in soon]
    lines.append("\nReply *used <#>* or *tossed <#>*, or ask *what can I cook?*")
    return "\n".join(lines)
