# SPDX-License-Identifier: Apache-2.0
"""What the crash sentinel asks of the device, as seen from outside `transport/` (ADR-0019, 0050).

The sentinel holds the rules and no process: every raw call is behind this interface, whose
implementation lives in `transport/` and has no parsing or logic. A failure to reach the
device is raised as `DeviceUnavailable`, any other failed read as another `PortError`.
"""

from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from datetime import timedelta
from typing import Protocol

from bombarda.domain.identity import DeviceId

# Both streams are read unfiltered (S-01): no `--pid`, no `--uid`.
LOG_BUFFERS = "crash,main,system"
EVENT_BUFFERS = "events"


@dataclass(frozen=True)
class DeviceClock:
    """The clock of the device: seconds since 1970, and the offset of its zone from UTC."""

    epoch: float
    offset: timedelta


class LogStream(Protocol):
    """One running `logcat`. It ends when the process does."""

    def lines(self) -> AsyncIterator[str]:
        """The lines of the stream, until it ends."""
        ...

    async def close(self) -> None:
        """Terminate the process, kill it after a short grace and reap it; safe to repeat."""
        ...


class CrashSources(Protocol):
    async def server_answers(self) -> bool:
        """Whether the adb server answers, without ever starting one."""
        ...

    async def device_clock(self, device: DeviceId) -> DeviceClock:
        """Read the clock of the device."""
        ...

    async def open_stream(self, device: DeviceId, buffers: str, since: float) -> LogStream:
        """Start `logcat -v threadtime -v epoch -T <since> -b <buffers>` and return once it runs.

        `since` is seconds since 1970 on the clock of the device. A stream that exits at once,
        or a device that cannot be reached, raises `DeviceUnavailable`.
        """
        ...

    async def running_processes(self, device: DeviceId) -> Mapping[int, str]:
        """The process name of every PID that runs now."""
        ...

    async def read_dropbox(self, device: DeviceId) -> str:
        """The output of `dumpsys dropbox --print data_app_anr`, bounded."""
        ...

    async def read_exit_info(self, device: DeviceId) -> str | None:
        """The output of `dumpsys activity exit-info`, or `None` where the device has none."""
        ...
