# SPDX-License-Identifier: Apache-2.0
"""The crashes of the watch, queued so that the machine takes them one at a time (ADR-0056).

One reader task copies `CrashWatch.events()` into a queue. The machine takes from the queue
between its commands, so a failure that arrives while a command runs is seen after the command
is in the history (state machine §4.2).
"""

import asyncio
from dataclasses import dataclass

from bombarda.application.session.waiting import reap
from bombarda.domain.crash import CaptureGap, CrashEvent
from bombarda.domain.ports import CrashWatch


@dataclass(frozen=True)
class FeedFailed:
    """The watch raised: the capture is lost."""

    error: Exception


@dataclass(frozen=True)
class FeedEnded:
    """The watch ended, which it does only when it is closed."""


FeedItem = CrashEvent | CaptureGap | FeedFailed | FeedEnded


class CrashFeed:
    def __init__(self, watch: CrashWatch) -> None:
        self._watch = watch
        self._queue: asyncio.Queue[FeedItem] = asyncio.Queue()
        self._reader: asyncio.Task[None] | None = None

    def start(self) -> None:
        self._reader = asyncio.get_running_loop().create_task(self._read(), name="crash-feed")

    async def get(self) -> FeedItem:
        """Wait for the next item."""
        return await self._queue.get()

    def ready(self) -> list[FeedItem]:
        """Take everything that is queued now, without waiting."""
        items: list[FeedItem] = []
        while not self._queue.empty():
            items.append(self._queue.get_nowait())
        return items

    async def stop(self) -> None:
        """End the reader task, and wait until it has ended."""
        if self._reader is not None and not self._reader.done():
            self._reader.cancel()
        if self._reader is not None:
            await reap(self._reader)

    async def _read(self) -> None:
        try:
            async for event in self._watch.events():
                self._queue.put_nowait(event)
        except Exception as error:
            self._queue.put_nowait(FeedFailed(error))
        else:
            self._queue.put_nowait(FeedEnded())
