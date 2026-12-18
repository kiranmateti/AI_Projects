"""Household sharing: one pantry for the whole family, whichever front end each person uses."""
from __future__ import annotations

from enum import Enum

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .db import Household, User, active_items


class JoinResult(str, Enum):
    joined = "joined"
    bad_code = "bad_code"
    already_member = "already_member"


def get_household(s: Session, user: User) -> Household:
    return s.get(Household, user.household_id)


def members(s: Session, user: User) -> list[User]:
    return list(s.scalars(select(User).where(User.household_id == user.household_id).order_by(User.id)))


def join(s: Session, user: User, code: str) -> JoinResult:
    hh = s.scalar(select(Household).where(Household.invite_code == (code or "").strip().upper()))
    if not hh:
        return JoinResult.bad_code
    if hh.id == user.household_id:
        return JoinResult.already_member
    old = user.household_id
    user.household_id = hh.id
    s.flush()
    # Bring a solo user's items along so nothing is lost.
    others = s.scalar(select(func.count()).select_from(User).where(User.household_id == old))
    if not others:
        for it in active_items(s, old):
            it.household_id, it.num = hh.id, hh.next_item_num
            hh.next_item_num += 1
    return JoinResult.joined
