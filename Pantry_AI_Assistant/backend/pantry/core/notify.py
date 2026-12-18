"""Channel-agnostic notifications. Each front end that can reach people provides a Notifier."""
from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date
from typing import Protocol

from .db import Item, User

log = logging.getLogger(__name__)


@dataclass
class DigestReport:
    user: User
    today: date
    expired: list[Item]
    soon: list[Item]

    @property
    def empty(self) -> bool:
        return not self.expired and not self.soon


def summary_names(items: list[Item], limit: int = 4) -> str:
    names = [i.name for i in items[:limit]]
    more = len(items) - limit
    return ", ".join(names) + (f" +{more} more" if more > 0 else "")


class Notifier(Protocol):
    channel: str  # "whatsapp" | "push"

    def can_reach(self, user: User) -> bool: ...

    async def send_digest(self, report: DigestReport) -> bool: ...


class NotificationRouter:
    """Picks where each person's notifications go, based on their digest_channel setting.

    auto: the app (push) if they have it installed, otherwise WhatsApp. both: every channel they use.
    """

    def __init__(self, notifiers: list[Notifier]):
        self.notifiers = {n.channel: n for n in notifiers}

    def targets(self, user: User) -> list[Notifier]:
        reachable = [n for n in self.notifiers.values() if n.can_reach(user)]
        pref = user.digest_channel or "auto"
        if pref == "both":
            return reachable
        if pref in self.notifiers:
            n = self.notifiers[pref]
            if n in reachable:
                return [n]
        # auto, or the preferred channel can't reach them: fall back to the first that can
        order = ["push", "whatsapp"]
        reachable.sort(key=lambda n: order.index(n.channel) if n.channel in order else len(order))
        return reachable[:1]

    async def send_digest(self, report: DigestReport) -> bool:
        sent = False
        for n in self.targets(report.user):
            try:
                sent = await n.send_digest(report) or sent
            except Exception:
                log.exception("%s digest for user %s failed", n.channel, report.user.id)
        return sent
