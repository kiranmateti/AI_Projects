"""Delivers digests over WhatsApp: free-form text inside the 24h window, the approved template outside it."""
from __future__ import annotations

import logging
from datetime import timedelta

from ...config import get_settings
from ...core.db import User, utcnow
from ...core.notify import DigestReport, summary_names
from ...core.users import WHATSAPP
from .client import WhatsAppClient, WhatsAppError
from .formatting import digest_text

log = logging.getLogger(__name__)
SERVICE_WINDOW = timedelta(hours=23, minutes=30)  # small safety margin under 24h


class WhatsAppNotifier:
    channel = WHATSAPP

    def __init__(self, wa: WhatsAppClient):
        self.wa = wa

    def can_reach(self, user: User) -> bool:
        ident = user.identity(WHATSAPP)
        return bool(ident and ident.channel_account)

    async def send_digest(self, r: DigestReport) -> bool:
        ident = r.user.identity(WHATSAPP)
        in_window = ident.last_inbound_at and (utcnow() - ident.last_inbound_at) < SERVICE_WINDOW
        try:
            if in_window:
                await self.wa.send_text(ident.channel_account, ident.external_id,
                                        digest_text(r.user, r.today, r.expired, r.soon))
            else:
                profile = get_settings().profile_for(ident.channel_account)
                await self.wa.send_template(
                    ident.channel_account, ident.external_id, profile.digest_template, profile.template_language,
                    [str(len(r.soon)), summary_names(r.soon) or "none", str(len(r.expired)),
                     summary_names(r.expired) or "none"],
                )
            return True
        except WhatsAppError as e:
            log.error("WhatsApp digest to ...%s failed: %s", ident.external_id[-4:], e)
            return False
