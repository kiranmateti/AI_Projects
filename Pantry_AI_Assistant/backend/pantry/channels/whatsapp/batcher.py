"""Collect a burst of messages per person and answer once.

People often send several barcode photos in a row. Every reply costs money and attention, so we wait
a few seconds after the last message from a person, then send one combined reply.
This buffer is in memory, so run a single worker process (or swap in Redis when scaling out).
"""
from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Awaitable, Callable

from .conversation import Inbound

log = logging.getLogger(__name__)

Flush = Callable[[list[Inbound]], Awaitable[None]]


class Batcher:
    def __init__(self, flush: Flush, window: float):
        self.flush, self.window = flush, window
        self._buf: dict[str, list[Inbound]] = defaultdict(list)
        self._timers: dict[str, asyncio.Task] = {}
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    def add(self, msg: Inbound) -> None:
        key = f"{msg.phone_number_id}:{msg.wa_id}"
        self._buf[key].append(msg)
        if t := self._timers.get(key):
            t.cancel()
        self._timers[key] = asyncio.create_task(self._later(key))

    async def _later(self, key: str) -> None:
        try:
            await asyncio.sleep(self.window)
        except asyncio.CancelledError:
            return
        async with self._locks[key]:  # keep one person's replies in order
            msgs = self._buf.pop(key, [])
            self._timers.pop(key, None)
            if msgs:
                try:
                    await self.flush(msgs)
                except Exception:
                    log.exception("failed to process batch for %s", key)

    async def drain(self) -> None:
        """Flush everything now (used on shutdown and in tests)."""
        for key in list(self._timers):
            if t := self._timers.pop(key, None):
                t.cancel()
            async with self._locks[key]:
                msgs = self._buf.pop(key, [])
                if msgs:
                    await self.flush(msgs)
