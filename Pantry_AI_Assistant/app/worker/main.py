"""Starts the RQ worker that processes inbound messages."""

from rq import Worker

from app.logging_setup import configure_logging
from app.queue import INBOUND_QUEUE, get_redis


def main() -> None:
    configure_logging()
    # with_scheduler runs the delayed retries of failed jobs
    Worker([INBOUND_QUEUE], connection=get_redis()).work(with_scheduler=True)


if __name__ == "__main__":
    main()
