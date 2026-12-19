from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.core.messages import InboundMessage
from app.db.models import ProcessedMessage


def claim_message(session: Session, message: InboundMessage) -> bool:
    """Records the message id. Returns False if it was already processed."""
    result = session.execute(
        insert(ProcessedMessage)
        .values(message_id=message.dedupe_key, channel=message.channel, received_at=message.received_at)
        .on_conflict_do_nothing(index_elements=["message_id"])
        .returning(ProcessedMessage.message_id)
    )
    return result.first() is not None
