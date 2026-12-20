# SPDX-License-Identifier: Apache-2.0
"""What the crash sentinel reads from the device, over a transport that returns canned text."""

from datetime import timedelta

import pytest

from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId
from bombarda.infrastructure.platforms.android.adb_sources import (
    AdbCrashSources,
    parse_device_clock,
    parse_processes,
)
from bombarda.infrastructure.platforms.android.crash_sources import LogStream
from bombarda.infrastructure.platforms.android.transport.logcat import ShellRead

DEVICE = DeviceId("emulator-5554")


class Transport:
    def __init__(self, **reads: ShellRead) -> None:
        self.reads = reads
        self.asked: list[tuple[str, str]] = []
        self.stream: LogStream | None = None

    def server_answers(self) -> bool:
        return True

    async def open_stream(self, serial: str, buffers: str, since: float) -> LogStream:
        self.asked.append(("stream", f"{serial} {buffers} {since}"))
        assert self.stream is not None
        return self.stream

    def _read(self, name: str, serial: str) -> ShellRead:
        self.asked.append((name, serial))
        return self.reads[name]

    def device_date(self, serial: str) -> ShellRead:
        return self._read("date", serial)

    def process_list(self, serial: str) -> ShellRead:
        return self._read("ps", serial)

    def dropbox_anrs(self, serial: str) -> ShellRead:
        return self._read("dropbox", serial)

    def exit_info(self, serial: str) -> ShellRead:
        return self._read("exit", serial)


def test_the_clock_is_the_epoch_and_the_offset_of_the_zone() -> None:
    clock = parse_device_clock("1797704311.106123456\n+0100\n")
    assert (clock.epoch, clock.offset) == (1797704311.106123456, timedelta(hours=1))
    assert parse_device_clock("1.5\n-0330").offset == -timedelta(hours=3, minutes=30)


@pytest.mark.parametrize("text", ["", "1.5", "x\n+0100", "1.5\n+01", "1.5\nUTC"])
def test_a_clock_that_cannot_be_read_is_a_port_error(text: str) -> None:
    with pytest.raises(PortError):
        parse_device_clock(text)


def test_the_processes_skip_the_header_and_keep_the_names() -> None:
    text = "  PID NAME\n    1 init\n 1017 com.android.systemui\n 2040 com.app:service\nbad row\n"
    assert parse_processes(text) == {
        1: "init",
        1017: "com.android.systemui",
        2040: "com.app:service",
    }


@pytest.mark.asyncio
async def test_each_read_is_made_for_the_device() -> None:
    transport = Transport(
        date=ShellRead(0, "10.5\n+0200\n"),
        ps=ShellRead(0, "PID NAME\n7 a.b\n"),
        dropbox=ShellRead(0, "entry"),
        exit=ShellRead(0, "timestamp=..."),
    )
    sources = AdbCrashSources(transport)
    assert (await sources.device_clock(DEVICE)).offset == timedelta(hours=2)
    assert await sources.running_processes(DEVICE) == {7: "a.b"}
    assert await sources.read_dropbox(DEVICE) == "entry"
    assert await sources.read_exit_info(DEVICE) == "timestamp=..."
    assert await sources.server_answers() is True
    assert {serial for _, serial in transport.asked} == {"emulator-5554"}


@pytest.mark.asyncio
async def test_a_failed_read_is_an_unreachable_device() -> None:
    sources = AdbCrashSources(Transport(ps=ShellRead(1, "")))
    with pytest.raises(DeviceUnavailable, match="emulator-5554"):
        await sources.running_processes(DEVICE)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "read",
    [
        ShellRead(0, "Unknown command: exit-info\nBad activity command, or no activities match\n"),
        ShellRead(1, ""),
    ],
)
async def test_a_device_without_exit_info_has_none(read: ShellRead) -> None:
    assert await AdbCrashSources(Transport(exit=read)).read_exit_info(DEVICE) is None


@pytest.mark.asyncio
async def test_a_stream_is_opened_for_the_serial() -> None:
    transport = Transport()
    transport.stream = object()  # type: ignore[assignment]
    sources = AdbCrashSources(transport)
    assert await sources.open_stream(DEVICE, "events", 5.0) is transport.stream
    assert transport.asked == [("stream", "emulator-5554 events 5.0")]
