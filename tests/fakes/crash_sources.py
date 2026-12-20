# SPDX-License-Identifier: Apache-2.0
"""Fake data sources for the Android crash sentinel: scripted log streams and reads."""

import asyncio
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from datetime import timedelta

from bombarda.domain.errors import CaptureFailed, DeviceUnavailable
from bombarda.domain.identity import DeviceId
from bombarda.infrastructure.platforms.android.crash_sources import DeviceClock

_END = object()


class FakeLogStream:
    """A `logcat` that says what it is given, ends when told to or when it is closed."""

    def __init__(self) -> None:
        self._queue: asyncio.Queue[object] = asyncio.Queue()
        self.closed = 0
        self.ended = False

    def push(self, *lines: str) -> None:
        for line in lines:
            self._queue.put_nowait(line)

    def end(self) -> None:
        """The process exits."""
        self._queue.put_nowait(_END)

    def break_with(self, error: Exception) -> None:
        self._queue.put_nowait(error)

    def lines(self) -> AsyncIterator[str]:
        return self._read()

    async def _read(self) -> AsyncIterator[str]:
        while not self.ended:
            item = await self._queue.get()
            if item is _END:
                self.ended = True
            elif isinstance(item, Exception):
                self.ended = True
                raise item
            else:
                assert isinstance(item, str)
                yield item

    async def close(self) -> None:
        self.closed += 1
        if not self.ended:
            self.ended = True
            self._queue.put_nowait(_END)


@dataclass(frozen=True)
class Opened:
    buffers: str
    since: float
    stream: FakeLogStream


class FakeCrashSources:
    """The device side of the sentinel: a clock, streams, and what the one-off reads return."""

    def __init__(self, epoch: float = 1_800_000_000.0, offset: timedelta = timedelta()) -> None:
        self.epoch = epoch
        self.offset = offset
        self.answers = True
        self.unreachable = False
        self.refusals = 0  # how many of the next opens raise `DeviceUnavailable`
        self.processes: dict[int, str] = {}
        self.dropbox = ""
        self.dropbox_reads: list[float] = []
        self.exit_info: str | None = None
        self.fail_reads = False
        self.opened: list[Opened] = []
        self.server_checks = 0

    def streams(self, buffers: str) -> list[FakeLogStream]:
        return [o.stream for o in self.opened if o.buffers == buffers]

    def latest(self, buffers: str) -> FakeLogStream:
        return self.streams(buffers)[-1]

    async def server_answers(self) -> bool:
        self.server_checks += 1
        return self.answers

    async def device_clock(self, device: DeviceId) -> DeviceClock:
        if self.unreachable:
            raise DeviceUnavailable("the device is gone")
        return DeviceClock(self.epoch, self.offset)

    async def open_stream(self, device: DeviceId, buffers: str, since: float) -> FakeLogStream:
        if self.unreachable:
            raise DeviceUnavailable("the device is gone")
        if self.refusals:
            self.refusals -= 1
            raise DeviceUnavailable("the stream exited at once")
        stream = FakeLogStream()
        self.opened.append(Opened(buffers, since, stream))
        return stream

    async def running_processes(self, device: DeviceId) -> Mapping[int, str]:
        if self.fail_reads:
            raise CaptureFailed("ps failed")
        return dict(self.processes)

    async def read_dropbox(self, device: DeviceId) -> str:
        self.dropbox_reads.append(self.epoch)
        if self.fail_reads:
            raise CaptureFailed("dumpsys failed")
        return self.dropbox

    async def read_exit_info(self, device: DeviceId) -> str | None:
        if self.fail_reads:
            raise CaptureFailed("dumpsys failed")
        return self.exit_info
