"""Redis connection and the job queue."""

from functools import lru_cache

from redis import Redis
from rq import Queue

from app.config import get_settings

INBOUND_QUEUE = "inbound"
DEDUPE_TTL_SECONDS = 24 * 60 * 60


@lru_cache
def get_redis() -> Redis:
    return Redis.from_url(get_settings().redis_url)


def get_queue() -> Queue:
    return Queue(INBOUND_QUEUE, connection=get_redis())
