"""Push notifications for the mobile app.

The PushSender interface is what a real provider plugs into: Firebase Cloud Messaging covers both
Android and iOS (FCM forwards to APNs), so one FcmPushSender is enough once the app exists. Until
then LogPushSender records what would be sent, so digests and the router can be built and tested.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy.orm import object_session

from ..core.db import User
from ..core.notify import DigestReport, summary_names

log = logging.getLogger(__name__)


@dataclass
class PushMessage:
    title: str
    body: str
    data: dict[str, str] = field(default_factory=dict)


class PushSender(Protocol):
    async def send(self, platform: str, token: str, msg: PushMessage) -> bool:
        """Return False if the token is no longer valid (app uninstalled), so it can be removed."""
        ...


class LogPushSender:
    """Development stand-in: logs pushes instead of sending them."""

    def __init__(self):
        self.sent: list[tuple[str, str, PushMessage]] = []

    async def send(self, platform: str, token: str, msg: PushMessage) -> bool:
        self.sent.append((platform, token, msg))
        log.info("push to %s ...%s: %s | %s", platform, token[-6:], msg.title, msg.body)
        return True


def digest_push(r: DigestReport) -> PushMessage:
    parts = []
    if r.soon:
        parts.append(f"Use soon: {summary_names(r.soon)}")
    if r.expired:
        parts.append(f"Expired: {summary_names(r.expired)}")
    n = len(r.soon) + len(r.expired)
    return PushMessage(title=f"Pantry check: {n} item{'s' if n != 1 else ''} need attention",
                       body=". ".join(parts), data={"type": "digest", "screen": "expiring"})


class PushNotifier:
    channel = "push"

    def __init__(self, sender: PushSender):
        self.sender = sender

    def can_reach(self, user: User) -> bool:
        return bool(user.devices)

    async def send_digest(self, r: DigestReport) -> bool:
        return await self.send_to_user(r.user, digest_push(r))

    async def send_to_user(self, user: User, msg: PushMessage) -> bool:
        """Send to every device of a user that is attached to an open session."""
        s = object_session(user)
        sent = False
        for d in list(user.devices):
            if await self.sender.send(d.platform, d.push_token, msg):
                sent = True
            elif s is not None:
                s.delete(d)  # token is dead: app uninstalled or token rotated
        return sent
