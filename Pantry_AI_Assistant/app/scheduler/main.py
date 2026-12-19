"""Scheduled jobs. Phase 0 only logs a heartbeat; digests and nudges arrive in phase 4."""

import logging

from apscheduler.schedulers.blocking import BlockingScheduler

from app.logging_setup import configure_logging

log = logging.getLogger(__name__)


def heartbeat() -> None:
    log.info("Scheduler is running")


def main() -> None:
    configure_logging()
    scheduler = BlockingScheduler(timezone="UTC")
    scheduler.add_job(heartbeat, "interval", hours=1)
    heartbeat()
    scheduler.start()


if __name__ == "__main__":
    main()
