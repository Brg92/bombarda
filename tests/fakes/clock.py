# SPDX-License-Identifier: Apache-2.0
"""A clock that only moves when a test says so."""

import asyncio
import heapq
from datetime import UTC, datetime, timedelta


async def let_tasks_run(turns: int = 25) -> None:
    for _ in range(turns):
        await asyncio.sleep(0)


class ManualClock:
    """The clock of the Android sentinel and of a session, with a sleep that lasts until time moves.

    `now` is the monotonic reading the sentinel asks for; a session asks for `monotonic` (the
    same reading) and for `utc_now`, which is `epoch` plus it.
    """

    def __init__(self, epoch: datetime | None = None) -> None:
        self._epoch = epoch or datetime(2026, 12, 20, 12, 0, tzinfo=UTC)
        self._now = 0.0
        self._count = 0
        self._sleepers: list[tuple[float, int, asyncio.Future[None]]] = []
        self.slept: list[float] = []

    def now(self) -> float:
        return self._now

    def monotonic(self) -> float:
        return self._now

    def utc_now(self) -> datetime:
        return self._epoch + timedelta(seconds=self._now)

    def next_deadline(self) -> float | None:
        """The moment the first sleeper that is still waiting wakes, or `None` when none is."""
        while self._sleepers and self._sleepers[0][2].done():
            heapq.heappop(self._sleepers)
        return self._sleepers[0][0] if self._sleepers else None

    async def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        self._count += 1
        heapq.heappush(self._sleepers, (self._now + seconds, self._count, future))
        await future

    async def advance(self, seconds: float) -> None:
        """Move time on, waking each sleeper at its own moment and letting its task run."""
        target = self._now + seconds
        await let_tasks_run()
        while self._sleepers and self._sleepers[0][0] <= target:
            moment, _, future = heapq.heappop(self._sleepers)
            self._now = max(self._now, moment)
            if not future.cancelled():
                future.set_result(None)
            await let_tasks_run()
        self._now = target
        await let_tasks_run()
