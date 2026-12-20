# SPDX-License-Identifier: Apache-2.0
"""Scripted lines, a rig of fakes and a reader, for the tests of the Android crash watch."""

import asyncio
from collections.abc import AsyncIterator
from typing import Final

from bombarda.domain.crash import CaptureGap, CrashEvent
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import CrashWatch
from bombarda.domain.secret import Placeholder, Secret
from bombarda.infrastructure.platforms.android.crash_sources import EVENT_BUFFERS, LOG_BUFFERS
from bombarda.infrastructure.platforms.android.sentinel import AndroidCrashSentinel
from tests.fakes.clock import ManualClock
from tests.fakes.crash_sources import FakeCrashSources, FakeLogStream

APP: Final = PackageName("com.example.app")
DEVICE: Final = DeviceId("emulator-5554")
START: Final = 1_800_000_000.0
NPE: Final = "java.lang.NullPointerException"


def line(
    at: float, pid: int, tag: str, message: str, level: str = "E", tid: int | None = None
) -> str:
    """One line as `logcat -v threadtime -v epoch` prints it."""
    return f"{START + at:14.3f} {pid:5d} {tid or pid:5d} {level} {tag:<8}: {message}"


def java_report(
    at: float, pid: int = 100, process: str = APP.value, message: str = "boom"
) -> list[str]:
    return [
        line(at, pid, "AndroidRuntime", "FATAL EXCEPTION: main"),
        line(at, pid, "AndroidRuntime", f"Process: {process}, PID: {pid}"),
        line(at, pid, "AndroidRuntime", f"{NPE}: {message}"),
        line(at, pid, "AndroidRuntime", "\tat com.example.app.Main.run(Main.java:12)"),
        line(at, pid, "AndroidRuntime", "\tat android.os.Handler.handle(Handler.java:5)"),
    ]


def crash_record(at: float, pid: int = 100, process: str = APP.value, message: str = "boom") -> str:
    return line(at, 759, "am_crash", f"[{pid},0,{process},8,{NPE},{message},Main.java,12,0]", "I")


def process_start(at: float, pid: int, process: str) -> str:
    return line(at, 759, "am_proc_start", f"[0,{pid},10228,{process},activity,{{a/b}}]", "I")


class Collector:
    """Reads a watch in the background, as the application does."""

    def __init__(self, watch: CrashWatch) -> None:
        self.items: list[CrashEvent | CaptureGap] = []
        self.error: DeviceUnavailable | None = None
        self.ended = False
        self.task = asyncio.get_running_loop().create_task(self._run(watch.events()))

    async def _run(self, events: AsyncIterator[CrashEvent | CaptureGap]) -> None:
        try:
            async for item in events:
                self.items.append(item)
        except DeviceUnavailable as error:
            self.error = error
        self.ended = True

    @property
    def crashes(self) -> list[CrashEvent]:
        return [item for item in self.items if isinstance(item, CrashEvent)]

    @property
    def gaps(self) -> list[CaptureGap]:
        return [item for item in self.items if isinstance(item, CaptureGap)]


class Rig:
    def __init__(self) -> None:
        self.sources = FakeCrashSources(START)
        self.clock = ManualClock()
        self.sentinel = AndroidCrashSentinel(self.sources, self.clock)

    async def watch(self, secrets: dict[Placeholder, Secret] | None = None) -> CrashWatch:
        return await self.sentinel.open(DEVICE, APP, secrets or {})

    @property
    def logs(self) -> FakeLogStream:
        return self.sources.latest(LOG_BUFFERS)

    @property
    def events(self) -> FakeLogStream:
        return self.sources.latest(EVENT_BUFFERS)

    def device_now(self, seconds: float) -> None:
        self.sources.epoch = START + seconds
