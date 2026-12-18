"""Pantry inventory rules shared by every front end.

Nothing in this module knows about WhatsApp, HTTP or message formatting. Front ends call these
functions and present the results their own way.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from .dates import describe_expiry
from .db import Household, Item, ProductCache, User, active_items, utcnow
from .shelf_life import default_location, estimate_expiry

LOCATIONS = ("pantry", "fridge", "freezer")
LOCATION_ALIASES = {"pantry": "pantry", "fridge": "fridge", "refrigerator": "fridge", "freezer": "freezer",
                    "cupboard": "pantry", "shelf": "pantry"}
CLOSED_STATUSES = ("used", "wasted")


class NotFound(LookupError):
    pass


class Invalid(ValueError):
    pass


def check_location(location: str | None) -> str | None:
    if location is None:
        return None
    loc = LOCATION_ALIASES.get(location.lower())
    if not loc:
        raise Invalid(f"location must be one of {', '.join(LOCATIONS)}")
    return loc


def add_item(s: Session, user: User, today: date, name: str, *, brand: str | None = None,
             barcode: str | None = None, category: str | None = None, location: str | None = None,
             quantity: float = 1, expiry: date | None = None, via: str | None = None) -> Item:
    name = (name or "").strip()
    if not name:
        raise Invalid("name is required")
    if quantity <= 0:
        raise Invalid("quantity must be positive")
    hh = s.get(Household, user.household_id, with_for_update=True)
    location = check_location(location) or default_location(category)
    estimated = expiry is None
    if expiry is None:
        expiry = estimate_expiry(category, location, today)
    it = Item(household_id=hh.id, num=hh.next_item_num, name=name[:200], brand=brand, barcode=barcode,
              category=category, location=location, quantity=quantity, expiry=expiry, expiry_estimated=estimated,
              added_by_user_id=user.id, added_via=via)
    hh.next_item_num += 1
    s.add(it)
    s.flush()
    return it


def get_item(s: Session, user: User, *, item_id: int | None = None, num: int | None = None) -> Item:
    q = select(Item).where(Item.household_id == user.household_id)
    q = q.where(Item.id == item_id) if item_id is not None else q.where(Item.num == num)
    it = s.scalar(q)
    if not it:
        raise NotFound(f"#{num}" if num is not None else f"item {item_id}")
    return it


def list_items(s: Session, user: User, location: str | None = None, status: str = "active") -> list[Item]:
    location = check_location(location)
    if status == "active":
        return active_items(s, user.household_id, location)
    if status not in CLOSED_STATUSES:
        raise Invalid("status must be active, used or wasted")
    q = select(Item).where(Item.household_id == user.household_id, Item.status == status)
    if location:
        q = q.where(Item.location == location)
    return list(s.scalars(q.order_by(Item.closed_at.desc()).limit(200)))


def close_item(it: Item, status: str) -> bool:
    """Mark an item used or wasted. Returns False if it was already closed."""
    if status not in CLOSED_STATUSES:
        raise Invalid("status must be used or wasted")
    if it.status != "active":
        return False
    it.status, it.closed_at = status, utcnow()
    return True


def reopen_item(it: Item) -> None:
    it.status, it.closed_at = "active", None


def set_expiry(it: Item, expiry: date) -> None:
    it.expiry, it.expiry_estimated = expiry, False


def move_item(it: Item, location: str, today: date) -> None:
    loc = check_location(location)
    if it.expiry_estimated:  # an estimate depends on where the item is kept
        it.expiry = estimate_expiry(it.category, loc, today)
    it.location = loc


def rename_item(s: Session, it: Item, name: str) -> None:
    name = (name or "").strip()
    if not name:
        raise Invalid("name is required")
    it.name = name[:200]
    if it.barcode:  # remember it so the next scan of this barcode gets the name
        c = s.get(ProductCache, it.barcode) or ProductCache(barcode=it.barcode)
        c.found, c.name, c.fetched_at = True, it.name, utcnow()
        s.merge(c)


def expiring(s: Session, user: User, today: date, days: int | None = None) -> tuple[list[Item], list[Item]]:
    """Return (expired, expiring soon) active items."""
    soon_cut = today + timedelta(days=get_settings().expiring_soon_days if days is None else days)
    items = active_items(s, user.household_id)
    expired = [i for i in items if i.expiry and i.expiry < today]
    soon = [i for i in items if i.expiry and today <= i.expiry <= soon_cut]
    return expired, soon


@dataclass
class MonthStats:
    used: int
    wasted: int

    @property
    def used_pct(self) -> int | None:
        total = self.used + self.wasted
        return round(100 * self.used / total) if total else None


def month_stats(s: Session, user: User, today: date) -> MonthStats:
    start = datetime(today.year, today.month, 1)
    rows = s.execute(select(Item.status, func.count()).where(
        Item.household_id == user.household_id, Item.closed_at >= start).group_by(Item.status)).all()
    counts = dict(rows)
    return MonthStats(used=counts.get("used", 0), wasted=counts.get("wasted", 0))


def pantry_summary(s: Session, user: User, today: date, limit: int = 60) -> str:
    """Plain text pantry list for the assistant's context."""
    items = active_items(s, user.household_id)[:limit]
    return "\n".join(f"- {i.name} ({i.location}, {describe_expiry(i.expiry, today, 'MDY', i.expiry_estimated)})"
                     for i in items)
