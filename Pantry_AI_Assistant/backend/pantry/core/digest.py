"""Daily expiry digest at each person's chosen local hour, delivered on whichever channel they use."""
from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from .db import User, session_scope
from .inventory import expiring
from .notify import DigestReport, NotificationRouter


async def run_digest(router: NotificationRouter, now_utc: datetime | None = None) -> int:
    """Send due digests. Call hourly. Returns the number of people reached."""
    now_utc = now_utc or datetime.now(ZoneInfo("UTC"))
    sent = 0
    with session_scope() as s:
        users = list(s.scalars(select(User).where(User.digest_enabled.is_(True))
                               .options(selectinload(User.identities), selectinload(User.devices))))
        for user in users:
            local = now_utc.astimezone(ZoneInfo(user.timezone))
            if local.hour != user.digest_hour or user.last_digest_on == local.date():
                continue
            expired, soon = expiring(s, user, local.date())
            user.last_digest_on = local.date()  # mark even if empty, so we don't recheck all hour
            report = DigestReport(user=user, today=local.date(), expired=expired, soon=soon)
            if report.empty:
                continue
            if await router.send_digest(report):
                sent += 1
    return sent
