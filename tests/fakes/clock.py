# SPDX-License-Identifier: Apache-2.0
"""A clock that only moves when a test says so."""

import asyncio
import heapq


async def let_tasks_run(turns: int = 25) -> None:
    for _ in range(turns):
        await asyncio.sleep(0)


class ManualClock:
    """The `Clock` of the Android sentinel, with a sleep that lasts until time is advanced."""

    def __init__(self) -> None:
        self._now = 0.0
        self._count = 0
        self._sleepers: list[tuple[float, int, asyncio.Future[None]]] = []
        self.slept: list[float] = []

    def now(self) -> float:
        return self._now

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
