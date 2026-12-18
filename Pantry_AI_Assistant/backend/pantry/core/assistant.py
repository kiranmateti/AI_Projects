"""Claude calls: pantry Q&A (storage tips, recipes) and reading product photos without a barcode.

Used by every front end. `channel` only changes the reply style, never the rules.
"""
from __future__ import annotations

import base64
import json
import logging
from dataclasses import dataclass

import anthropic

from ..config import get_settings

log = logging.getLogger(__name__)

FALLBACK_BETA = "server-side-fallback-2026-07-01"

CHAT_SYSTEM = """You are Pantry Pal, an assistant that helps a household manage pantry, fridge and \
freezer food and waste less of it.

Scope: food storage, shelf life, food safety basics, using up ingredients, recipes and meal ideas, \
shopping and meal planning, and how to use Pantry Pal. If a message is about anything else, reply in one \
short sentence that you can only help with pantry and kitchen topics. Do not give medical, legal or \
financial advice. For food safety questions, be conservative and say "when in doubt, throw it out" for \
anything that may be spoiled.

When suggesting what to cook, prefer items that expire soonest from the household's pantry list, \
which is provided in the conversation. Never invent items they don't have without saying they'd need \
to buy them."""

# How replies should look on each front end. The rules above stay the same everywhere.
CHANNEL_STYLE = {
    "whatsapp": """Style: this is WhatsApp. Keep replies under 120 words unless asked for a full recipe. Use \
*bold* for item names, short lines, and simple dashes for lists. No markdown headings or tables.

Bot commands you can point people to: send a barcode photo to add an item, "list", "expiring", \
"used 3", "tossed 3", "exp 3 12/20", "add milk exp 12/20 fridge", "help".""",
    "app": """Style: this is the Pantry Pal mobile app. Keep replies under 150 words unless asked for a full \
recipe. Use Markdown: **bold** for item names, "-" bullet lists, and numbered steps for recipes. No tables.

In the app people add items with the Scan button (live barcode scan or a photo) or the + button, and \
mark items used or tossed from the item's screen. Point them there rather than to chat commands.""",
}


VISION_PROMPT = """This photo was sent to a pantry tracking app. No barcode could be read. Identify the main \
food or grocery product and any printed expiry, best before or use by date. Reply only with the JSON."""

VISION_SCHEMA = {
    "type": "object",
    "properties": {
        "is_food": {"type": "boolean", "description": "true if the photo shows a food or grocery item"},
        "name": {"type": "string", "description": "short product name, e.g. 'Greek yogurt' or 'bananas'"},
        "brand": {"type": "string", "description": "brand if visible, else empty"},
        "category": {
            "type": "string",
            "enum": ["dairy", "cheese", "eggs", "meat", "seafood", "bread", "produce", "frozen", "juice",
                     "beverage", "condiment", "canned", "dry", "snack", "spice", "other"],
        },
        "expiry_text": {"type": "string", "description": "the printed date exactly as shown, else empty"},
    },
    "required": ["is_food", "name", "brand", "category", "expiry_text"],
    "additionalProperties": False,
}


@dataclass
class VisionResult:
    is_food: bool
    name: str
    brand: str
    category: str
    expiry_text: str


_client: anthropic.AsyncAnthropic | None = None


def client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic()
    return _client


def _text_of(resp) -> str:
    return "".join(b.text for b in resp.content if b.type == "text").strip()


def system_prompt(channel: str) -> str:
    return CHAT_SYSTEM + "\n\n" + CHANNEL_STYLE.get(channel, CHANNEL_STYLE["app"])


async def answer(question: str, pantry_summary: str, history: list[dict] | None = None,
                 channel: str = "whatsapp") -> str:
    st = get_settings()
    if not st.ai_enabled:
        return "Tips and recipes are switched off right now."
    messages = list(history or [])
    messages.append({
        "role": "user",
        "content": f"<pantry>\n{pantry_summary or 'empty'}\n</pantry>\n\n{question}",
    })
    try:
        resp = await client().beta.messages.create(
            model=st.anthropic_model,
            max_tokens=4000,
            system=[{"type": "text", "text": system_prompt(channel), "cache_control": {"type": "ephemeral"}}],
            messages=messages,
            output_config={"effort": "low"},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.APIError as e:
        log.error("Claude chat failed: %s", e)
        return "Sorry, I couldn't think of an answer just now. Please try again in a minute."
    if resp.stop_reason == "refusal":
        return "Sorry, I can only help with pantry and kitchen topics."
    return _text_of(resp) or "Sorry, I didn't catch that. Could you ask another way?"


async def identify_image(image_bytes: bytes, mime: str) -> VisionResult | None:
    st = get_settings()
    if not st.ai_enabled:
        return None
    media_type = mime if mime in ("image/jpeg", "image/png", "image/webp", "image/gif") else "image/jpeg"
    try:
        resp = await client().beta.messages.create(
            model=st.anthropic_model,
            max_tokens=2000,
            messages=[{"role": "user", "content": [
                {"type": "image", "source": {"type": "base64", "media_type": media_type,
                                             "data": base64.standard_b64encode(image_bytes).decode()}},
                {"type": "text", "text": VISION_PROMPT},
            ]}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": VISION_SCHEMA}},
            betas=[FALLBACK_BETA],
            fallbacks="default",
        )
    except anthropic.APIError as e:
        log.error("Claude vision failed: %s", e)
        return None
    if resp.stop_reason in ("refusal", "max_tokens"):
        return None
    try:
        data = json.loads(_text_of(resp))
    except json.JSONDecodeError:
        return None
    return VisionResult(**{k: data.get(k) or ("" if k != "is_food" else False) for k in VISION_SCHEMA["required"]})
