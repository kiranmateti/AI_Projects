"""Background jobs run by the RQ worker."""

import logging

from app.channels import deliver
from app.core.handler import handle
from app.core.messages import InboundMessage, OutboundMessage
from app.db.messages import claim_message
from app.db.session import new_session

log = logging.getLogger(__name__)


def process_inbound(data: dict) -> None:
    message = InboundMessage.from_dict(data)
    with new_session() as session:
        if not claim_message(session, message):
            log.info("Skipping %s: already processed", message.dedupe_key)
            return
        for reply in handle(message):
            deliver(
                OutboundMessage(
                    channel=message.channel,
                    recipient_id=message.sender_id,
                    channel_account=message.channel_account,
                    reply=reply,
                )
            )
        # Commit only after the reply is sent, so a failed send can be retried.
        session.commit()
    log.info("Processed %s", message.dedupe_key)
