# SPDX-License-Identifier: Apache-2.0
"""The crash sentinel's view of the device, read through the adb transport (ADR-0050).

`transport/logcat.py` runs the programs and returns their text; this module turns that text
into what `CrashSources` promises. Every blocking call goes through `run_blocking`, so that a
cancelled session ends the program instead of waiting for it (ADR-0053).
"""

from collections.abc import Mapping
from datetime import timedelta
from typing import Protocol

from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId
from bombarda.domain.text import one_line
from bombarda.infrastructure.platforms.android.crash_sources import DeviceClock, LogStream
from bombarda.infrastructure.platforms.android.transport.logcat import ShellRead
from bombarda.infrastructure.platforms.android.transport.process import run_blocking

# What `dumpsys activity` prints on a device that has no `exit-info` (Android 10).
_NO_EXIT_INFO = ("Unknown command: exit-info", "Bad activity command")


class SentinelTransport(Protocol):
    """What this module asks of `transport/logcat.py`."""

    def server_answers(self) -> bool: ...
    async def open_stream(self, serial: str, buffers: str, since: float) -> LogStream: ...
    def device_date(self, serial: str) -> ShellRead: ...
    def process_list(self, serial: str) -> ShellRead: ...
    def dropbox_anrs(self, serial: str) -> ShellRead: ...
    def exit_info(self, serial: str) -> ShellRead: ...


class AdbCrashSources:
    def __init__(self, transport: SentinelTransport) -> None:
        self._transport = transport

    async def server_answers(self) -> bool:
        return await run_blocking(self._transport.server_answers)

    async def device_clock(self, device: DeviceId) -> DeviceClock:
        text = await self._read(self._transport.device_date, device)
        return parse_device_clock(text)

    async def open_stream(self, device: DeviceId, buffers: str, since: float) -> LogStream:
        return await self._transport.open_stream(device.value, buffers, since)

    async def running_processes(self, device: DeviceId) -> Mapping[int, str]:
        return parse_processes(await self._read(self._transport.process_list, device))

    async def read_dropbox(self, device: DeviceId) -> str:
        return await self._read(self._transport.dropbox_anrs, device)

    async def read_exit_info(self, device: DeviceId) -> str | None:
        read = await run_blocking(self._transport.exit_info, device.value)
        if read.code != 0 or any(marker in read.text for marker in _NO_EXIT_INFO):
            return None
        return read.text

    async def _read(self, call: "_Call", device: DeviceId) -> str:
        """The text of a read; `adb` failing is the device being out of reach."""
        read = await run_blocking(call, device.value)
        if read.code != 0:
            raise DeviceUnavailable(f"device {one_line(device.value)} could not be read")
        return read.text


class _Call(Protocol):
    def __call__(self, serial: str, /) -> ShellRead: ...


def parse_device_clock(text: str) -> DeviceClock:
    """`1797704311.106123456` and `+0100`, one per line."""
    lines = text.split()
    try:
        epoch = float(lines[0])
        zone = lines[1]
        sign = -1 if zone[0] == "-" else 1
        offset = sign * timedelta(hours=int(zone[1:3]), minutes=int(zone[3:5]))
    except (IndexError, ValueError) as error:
        raise PortError("the clock of the device could not be read") from error
    return DeviceClock(epoch, offset)


def parse_processes(text: str) -> dict[int, str]:
    """`ps -A -o PID,NAME`: a header, then `<pid> <name>` rows."""
    processes: dict[int, str] = {}
    for row in text.splitlines():
        parts = row.split(None, 1)
        if len(parts) == 2 and parts[0].isdigit():
            processes[int(parts[0])] = parts[1].strip()
    return processes
