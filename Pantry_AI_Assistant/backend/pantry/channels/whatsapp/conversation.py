"""WhatsApp chat front end: turns a burst of messages from one person into a single reply.

This module only parses chat commands and formats replies. Every pantry rule lives in pantry.core,
so the mobile app API gets exactly the same behaviour.
"""
from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy.orm import Session

from ...core import assistant, households, inventory, scanning
from ...core.dates import describe_expiry, fmt_date, parse_date
from ...core.db import Identity, Item, User, session_scope, utcnow
from ...core.inventory import LOCATION_ALIASES, NotFound
from ...core.users import WHATSAPP, get_or_create_whatsapp_user, local_today
from .client import WhatsAppClient, WhatsAppError
from .formatting import LOC_EMOJI, item_line

log = logging.getLogger(__name__)
VIA = WHATSAPP


@dataclass
class Inbound:
    id: str
    wa_id: str
    phone_number_id: str
    type: str  # text | image | other
    text: str = ""
    media_id: str | None = None
    mime: str = "image/jpeg"
    name: str | None = None


@dataclass
class Ctx:
    s: Session
    user: User
    ident: Identity
    today: date
    new_items: list[Item] = field(default_factory=list)
    parts: list[str] = field(default_factory=list)

    def line(self, it: Item) -> str:
        return item_line(it, self.user, self.today)


HELP = """*Pantry Pal* helps you track food and waste less. Here's how:

📷 Send a photo of a *barcode* to add an item (several at once is fine)
✍️ *add milk exp 12/20 fridge* to add by text
📋 *list* (or *fridge*, *freezer*, *pantry*) to see items
⏰ *expiring* for what to use first
✅ *used 3* when you finish item #3, 🗑️ *tossed 3* if it went bad
📅 *exp 3 12/20* to set a date, *move 3 freezer* to move it
📊 *stats* for used vs wasted this month
👨‍👩‍👧 *invite* to share your pantry with family
🔔 *digest off* / *digest at 7* for the daily expiry alert
💡 Ask anything: "how do I store cilantro?", "what can I cook tonight?\""""


def _nums(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"#?(\d+)", text)]


def _add(ctx: Ctx, name: str, **kw) -> Item:
    it = inventory.add_item(ctx.s, ctx.user, ctx.today, name, via=VIA, **kw)
    ctx.new_items.append(it)
    return it


def _find(ctx: Ctx, num: int) -> Item | None:
    try:
        return inventory.get_item(ctx.s, ctx.user, num=num)
    except NotFound:
        return None


# ---------- images ----------

async def handle_image(ctx: Ctx, msg: Inbound, wa: WhatsAppClient) -> None:
    try:
        data, mime = await wa.download_media(msg.media_id)
    except WhatsAppError as e:
        log.warning("media download failed: %s", e)
        ctx.parts.append("⚠️ I couldn't download that photo. Please try sending it again.")
        return
    caption = msg.text or ""
    cap_loc = next((LOCATION_ALIASES[w] for w in re.findall(r"[a-z]+", caption.lower()) if w in LOCATION_ALIASES),
                   None)
    cap_date = None
    m = re.search(r"(?:exp(?:iry|ires)?|bb|best before|use by)?\s*([0-9][0-9/.\-]+[0-9]|\d+\s*(?:d|days?|w|weeks?))",
                  caption.lower())
    if m:
        cap_date = parse_date(m.group(1), ctx.today, ctx.user.date_order)

    candidates = await scanning.scan_image(ctx.s, data, mime, ctx.today, ctx.user.date_order)
    if not candidates:
        ctx.parts.append("📷 I couldn't find a barcode or a food item in that photo. Try a closer, well lit shot "
                         "of the barcode, or type *add <item>*.")
        return
    for c in candidates:
        if c.found:
            _add(ctx, c.name, brand=c.brand, barcode=c.barcode, category=c.category, location=cap_loc,
                 expiry=cap_date or c.expiry)
        else:
            it = _add(ctx, f"Unknown item {c.barcode}", barcode=c.barcode, location=cap_loc, expiry=cap_date)
            ctx.parts.append(f"🔎 I don't know barcode {c.barcode} yet. Reply *name {it.num} <what it is>* "
                             "and I'll remember it.")


# ---------- text commands ----------

def _parse_add(ctx: Ctx, rest: str) -> tuple[str, str | None, float, date | None]:
    words = rest.split()
    location, expiry, qty = None, None, 1.0
    m = re.search(r"\b(?:exp(?:iry|ires)?|bb|use by|best before)\s+(.+?)(?=\s+(?:in\s+)?(?:the\s+)?"
                  r"(?:pantry|fridge|freezer|refrigerator|cupboard)\b|$)", rest, re.I)
    if m:
        expiry = parse_date(m.group(1), ctx.today, ctx.user.date_order)
        rest = (rest[: m.start()] + rest[m.end():]).strip()
        words = rest.split()
    kept = []
    for w in words:
        lw = w.lower().strip(",.")
        if lw in LOCATION_ALIASES:
            location = LOCATION_ALIASES[lw]
        elif lw in ("in", "the", "to") and location is None:
            continue
        elif re.fullmatch(r"x?\d+(\.\d+)?x?", lw) and not kept:
            qty = float(lw.strip("x"))
        elif re.fullmatch(r"x\d+", lw):
            qty = float(lw[1:])
        else:
            kept.append(w)
    return " ".join(kept).strip(" ,"), location, qty, expiry


def _close(ctx: Ctx, nums: list[int], status: str) -> str:
    done, missing = [], []
    for n in nums:
        it = _find(ctx, n)
        if it and inventory.close_item(it, status):
            done.append(it.name)
        else:
            missing.append(f"#{n}")
    verb = "✅ Marked as used" if status == "used" else "🗑️ Marked as tossed"
    out = f"{verb}: {', '.join(done)}." if done else ""
    if missing:
        out += f" I couldn't find {', '.join(missing)}." if out else f"I couldn't find {', '.join(missing)}. Send *list* to see numbers."
    if status == "wasted" and done:
        out += " Tip: send *expiring* each morning to catch things earlier."
    return out.strip()


def cmd_list(ctx: Ctx, location: str | None = None) -> str:
    items = inventory.list_items(ctx.s, ctx.user, location)
    if not items:
        where = f"your {location}" if location else "your pantry"
        return f"Nothing in {where} yet. Send a barcode photo or *add <item>* to start."
    lines = []
    for loc in ("fridge", "freezer", "pantry"):
        group = [i for i in items if i.location == loc]
        if group:
            lines.append(f"{LOC_EMOJI[loc]} *{loc.title()}*")
            lines += [ctx.line(i) for i in group[:40]]
            if len(group) > 40:
                lines.append(f"…and {len(group) - 40} more")
    return "\n".join(lines)


def cmd_expiring(ctx: Ctx) -> str:
    expired, soon = inventory.expiring(ctx.s, ctx.user, ctx.today)
    if not expired and not soon:
        return "🎉 Nothing expires in the next few days."
    out = []
    if expired:
        out.append("⚠️ *Expired*")
        out += [ctx.line(i) for i in expired]
    if soon:
        out.append("⏰ *Use soon*")
        out += [ctx.line(i) for i in soon]
    out.append("\nAsk me *what can I cook?* for ideas that use these up.")
    return "\n".join(out)


def cmd_stats(ctx: Ctx) -> str:
    st = inventory.month_stats(ctx.s, ctx.user, ctx.today)
    pct = st.used_pct
    if pct is None:
        return "📊 No items used or tossed this month yet."
    return f"📊 This month: *{st.used}* used, *{st.wasted}* tossed. You used {pct}% of what you finished. " + \
        ("Great job! 🌱" if pct >= 80 else "Let's get that higher. Check *expiring* daily.")


async def handle_text(ctx: Ctx, text: str) -> None:
    raw = text.strip()
    t = raw.lower()
    first, _, rest = t.partition(" ")
    rest_raw = raw[len(first):].strip()
    user, ident = ctx.user, ctx.ident

    # A bare date right after a single scan sets that item's expiry.
    if ident.pending_item_id and first not in ("add", "help"):
        if t in ("skip", "no", "later", "dont know", "don't know"):
            ident.pending_item_id = None
            ctx.parts.append("👍 Kept the estimated date.")
            return
        d = parse_date(t, ctx.today, user.date_order)
        if d:
            it = ctx.s.get(Item, ident.pending_item_id)
            ident.pending_item_id = None
            if it and it.household_id == user.household_id:
                inventory.set_expiry(it, d)
                ctx.parts.append(f"📅 *{it.name}* expires {fmt_date(d, user.date_order)}.")
                return

    if t in ("hi", "hello", "hey", "help", "menu", "start", "?"):
        ctx.parts.append(HELP)
    elif t in ("list", "pantry", "inventory", "items", "what do i have", "fridge", "freezer", "show"):
        ctx.parts.append(cmd_list(ctx, t if t in ("fridge", "freezer") else None))
    elif t in ("expiring", "expiry", "soon", "expired", "alerts", "use first"):
        ctx.parts.append(cmd_expiring(ctx))
    elif first in ("used", "ate", "finished", "done", "consumed") and _nums(rest):
        ctx.parts.append(_close(ctx, _nums(rest), "used"))
    elif first in ("tossed", "toss", "threw", "wasted", "binned", "trash", "spoiled", "discard") and _nums(rest):
        ctx.parts.append(_close(ctx, _nums(rest), "wasted"))
    elif first in ("exp", "expiry", "expires") and (m := re.match(r"#?(\d+)\s+(.+)", rest)):
        it, d = _find(ctx, int(m.group(1))), parse_date(m.group(2), ctx.today, user.date_order)
        if not it:
            ctx.parts.append(f"I couldn't find #{m.group(1)}. Send *list* to see numbers.")
        elif not d:
            ctx.parts.append("I couldn't read that date. Try *exp 3 12/20* or *exp 3 5 days*.")
        else:
            inventory.set_expiry(it, d)
            ctx.parts.append(f"📅 *{it.name}* expires {fmt_date(d, user.date_order)}.")
    elif first == "move" and (m := re.match(r"#?(\d+)\s+(?:to\s+)?(?:the\s+)?(\w+)", rest)) \
            and m.group(2) in LOCATION_ALIASES:
        it = _find(ctx, int(m.group(1)))
        if it:
            inventory.move_item(it, m.group(2), ctx.today)
            ctx.parts.append(f"{LOC_EMOJI[it.location]} Moved *{it.name}* to the {it.location}. "
                             f"{describe_expiry(it.expiry, ctx.today, user.date_order, it.expiry_estimated)}.")
        else:
            ctx.parts.append(f"I couldn't find #{m.group(1)}.")
    elif first == "name" and (m := re.match(r"#?(\d+)\s+(.+)", rest_raw)):
        it = _find(ctx, int(m.group(1)))
        if it:
            inventory.rename_item(ctx.s, it, m.group(2))
            ctx.parts.append(f"✏️ #{it.num} is now *{it.name}*.")
        else:
            ctx.parts.append(f"I couldn't find #{m.group(1)}.")
    elif first == "add" and rest_raw:
        name, loc, qty, exp = _parse_add(ctx, rest_raw)
        if not name:
            ctx.parts.append("What should I add? Try *add milk exp 12/20 fridge*.")
        else:
            _add(ctx, name, location=loc, quantity=qty, expiry=exp)
    elif t in ("stats", "waste", "report"):
        ctx.parts.append(cmd_stats(ctx))
    elif t in ("digest off", "alerts off", "stop alerts"):
        user.digest_enabled = False
        ctx.parts.append("🔕 Daily expiry alerts are off. Send *digest on* to turn them back on.")
    elif t in ("digest on", "alerts on"):
        user.digest_enabled = True
        ctx.parts.append(f"🔔 Daily expiry alerts are on at {user.digest_hour}:00.")
    elif (m := re.fullmatch(r"(?:digest|alerts?) at (\d{1,2})(?::00)?\s*(am|pm)?", t)):
        h = int(m.group(1)) % 12 + (12 if m.group(2) == "pm" else 0) if m.group(2) else int(m.group(1))
        if 0 <= h <= 23:
            user.digest_hour, user.digest_enabled = h, True
            ctx.parts.append(f"🔔 I'll send your expiry alert at {h}:00 each day.")
    elif t == "invite":
        hh = households.get_household(ctx.s, user)
        ctx.parts.append(f"👨‍👩‍👧 Ask family to message this number, or enter the code in the Pantry Pal app: "
                         f"*join {hh.invite_code}*\nThey'll share this pantry and get the daily alerts too.")
    elif first == "join" and rest:
        res = households.join(ctx.s, user, rest)
        ctx.parts.append({
            households.JoinResult.bad_code: "That invite code didn't match. Check it and try again.",
            households.JoinResult.already_member: "You're already in that household.",
            households.JoinResult.joined: "🏠 You've joined the household pantry. Send *list* to see it.",
        }[res])
    else:
        ctx.parts.append(await assistant.answer(raw, inventory.pantry_summary(ctx.s, user, ctx.today),
                                                channel=WHATSAPP))


# ---------- batch entry point ----------

def _new_items_reply(ctx: Ctx) -> str | None:
    items = ctx.new_items
    if not items:
        return None
    head = "✅ Added:" if len(items) > 1 else "✅ Added"
    if len(items) == 1:
        it = items[0]
        line = f"{head} {ctx.line(it)} → {LOC_EMOJI[it.location]} {it.location}"
        if it.expiry_estimated:
            ctx.ident.pending_item_id = it.id
            line += "\nReply with the printed date (e.g. " + ("20/12" if ctx.user.date_order == "DMY" else "12/20") \
                + ") or *skip* to keep the estimate."
        return line
    lines = [head] + [f"{ctx.line(i)} → {i.location}" for i in items]
    if any(i.expiry_estimated for i in items):
        lines.append("Dates marked est. are estimates. Set one with *exp <#> <date>*.")
    return "\n".join(lines)


async def process_batch(msgs: list[Inbound], wa: WhatsAppClient) -> tuple[str, str] | None:
    """Handle every message in a burst and return (phone_number_id, reply_text) to send once."""
    if not msgs:
        return None
    first = msgs[0]
    with session_scope() as s:
        r = get_or_create_whatsapp_user(s, first.wa_id, first.phone_number_id, first.name)
        r.identity.last_inbound_at = utcnow()
        ctx = Ctx(s=s, user=r.user, ident=r.identity, today=local_today(r.user))
        if r.is_new:
            ctx.parts.append("👋 Welcome! " + HELP)
        for m in msgs:
            if m.type == "image" and m.media_id:
                r.identity.pending_item_id = None
                await handle_image(ctx, m, wa)
            elif m.type == "text" and m.text:
                if r.is_new and m.text.strip().lower() in ("hi", "hello", "hey", "help", "menu", "start"):
                    continue
                await handle_text(ctx, m.text)
            else:
                ctx.parts.append("I can read text and photos. Send a barcode photo or *help*.")
        added = _new_items_reply(ctx)
        parts = ([added] if added else []) + ctx.parts
        reply = "\n\n".join(p for p in parts if p)
        return r.identity.channel_account, reply
