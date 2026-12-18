"""People and how they reach us. One user can have a WhatsApp identity, app logins, or both."""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import get_settings
from .db import Household, Identity, User

WHATSAPP = "whatsapp"
DIGEST_CHANNELS = ("auto", "whatsapp", "push", "both")


class InvalidPhone(ValueError):
    pass


def normalize_phone(raw: str) -> str:
    """Return E.164 ("+15551234567"). The caller must include the country code."""
    digits = re.sub(r"\D", "", raw or "")
    if raw.strip().startswith("00"):
        digits = digits[2:]
    if not 8 <= len(digits) <= 15 or digits.startswith("0"):
        raise InvalidPhone("Use the full number with country code, e.g. +15551234567")
    return "+" + digits


def valid_timezone(tz: str | None) -> bool:
    if not tz:
        return False
    try:
        ZoneInfo(tz)
        return True
    except (ZoneInfoNotFoundError, ValueError):
        return False


def local_today(user: User) -> date:
    try:
        return datetime.now(ZoneInfo(user.timezone)).date()
    except Exception:
        return date.today()


def _new_user(s: Session, *, phone: str | None, name: str | None, timezone: str, date_order: str) -> User:
    hh = Household()
    s.add(hh)
    s.flush()
    user = User(phone=phone, name=name, timezone=timezone, date_order=date_order, household_id=hh.id,
                digest_hour=get_settings().digest_hour)
    s.add(user)
    s.flush()
    return user


@dataclass
class Resolved:
    user: User
    identity: Identity
    is_new: bool  # first contact on this channel (the person may already use another front end)


def get_or_create_whatsapp_user(s: Session, wa_id: str, phone_number_id: str, name: str | None = None) -> Resolved:
    """Find the person behind a WhatsApp sender, creating them on first contact.

    A wa_id is the sender's phone number without "+", so someone who signed up in the app first is
    matched by phone and gets the same account and pantry.
    """
    ident = s.scalar(select(Identity).where(Identity.channel == WHATSAPP, Identity.external_id == wa_id))
    if ident:
        ident.channel_account = phone_number_id
        if name and not ident.display_name:
            ident.display_name = name
        if name and not ident.user.name:
            ident.user.name = name
        return Resolved(ident.user, ident, False)

    phone = "+" + wa_id if wa_id.isdigit() else None
    user = s.scalar(select(User).where(User.phone == phone)) if phone else None
    if user is None:
        profile = get_settings().profile_for(phone_number_id)
        user = _new_user(s, phone=phone, name=name, timezone=profile.timezone, date_order=profile.date_order)
    ident = Identity(user_id=user.id, channel=WHATSAPP, external_id=wa_id, channel_account=phone_number_id,
                     display_name=name)
    s.add(ident)
    s.flush()
    s.refresh(user)
    return Resolved(user, ident, True)


def get_or_create_by_phone(s: Session, phone: str, *, name: str | None = None, timezone: str | None = None,
                           date_order: str | None = None) -> tuple[User, bool]:
    """Used by app login. The phone must already be verified."""
    user = s.scalar(select(User).where(User.phone == phone))
    if user:
        return user, False
    default = get_settings().profile_for(None)
    user = _new_user(s, phone=phone, name=name, timezone=timezone if valid_timezone(timezone) else default.timezone,
                     date_order=date_order if date_order in ("MDY", "DMY") else default.date_order)
    return user, True
