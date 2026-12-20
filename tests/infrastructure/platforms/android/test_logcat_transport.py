# SPDX-License-Identifier: Apache-2.0
"""The programs of the crash sentinel, run against a stand-in for `adb` (ADR-0050, ADR-0053).

The stand-in is a shell script that records its arguments and its process id, so that what is
started, and whether it is gone afterwards, can be read. No device and no real `adb`.
"""

import asyncio
import os
import stat
import time
from collections.abc import AsyncIterator
from pathlib import Path

import pytest

from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.infrastructure.platforms.android.transport import process
from bombarda.infrastructure.platforms.android.transport.logcat import LogcatTransport
from bombarda.infrastructure.platforms.android.transport.process import run_blocking


class Endpoint:
    """The adb server of the stand-in: where it is, that it answers, and which `adb` to run."""

    server_host = "127.0.0.1"
    server_port = 5037

    def __init__(self, adb: Path | None) -> None:
        self._adb = adb

    def server_answers(self) -> bool:
        return True

    def system_adb(self) -> str | None:
        return None if self._adb is None else str(self._adb)


def _adb(directory: Path, body: str) -> Path:
    script = directory / "adb"
    script.write_text(
        "#!/bin/sh\n"
        f'echo "$$" > "{directory}/pid"\n'
        f'printf "%s\\n" "$@" > "{directory}/arguments"\n'
        f"{body}\n"
    )
    script.chmod(script.stat().st_mode | stat.S_IXUSR)
    return script


def _pid(directory: Path) -> int:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        text = (directory / "pid").read_text() if (directory / "pid").exists() else ""
        if text.strip():
            return int(text)
        time.sleep(0.01)
    raise AssertionError("the stand-in did not start")


def _gone(pid: int) -> bool:
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if not Path(f"/proc/{pid}").exists():
            return True
        time.sleep(0.01)
    return False


async def _until(lines: AsyncIterator[str], wanted: str) -> AsyncIterator[str]:
    async for line in lines:
        yield line
        if line == wanted:
            return


@pytest.fixture(autouse=True)
def _short_grace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process, "GRACE_SECONDS", 0.2)


@pytest.mark.asyncio
async def test_a_stream_starts_logcat_from_the_given_instant_on_the_buffers(tmp_path: Path) -> None:
    transport = LogcatTransport(Endpoint(_adb(tmp_path, 'echo one; echo "two"; exec sleep 60')))
    stream = await transport.open_stream("emulator-5554", "crash,main,system", 1797704311.1069)
    try:
        lines = stream.lines()
        assert [await anext(lines), await anext(lines)] == ["one", "two"]
    finally:
        await stream.close()
    assert (tmp_path / "arguments").read_text().split() == [
        "-H", "127.0.0.1", "-P", "5037", "-s", "emulator-5554",
        "logcat", "-v", "threadtime", "-v", "epoch", "-T", "1797704311.106", "-b",
        "crash,main,system",
    ]  # fmt: skip


@pytest.mark.asyncio
async def test_closing_a_stream_terminates_and_reaps_its_process(tmp_path: Path) -> None:
    transport = LogcatTransport(Endpoint(_adb(tmp_path, "exec sleep 60")))
    stream = await transport.open_stream("s", "events", 1.0)
    pid = _pid(tmp_path)
    await stream.close()
    assert _gone(pid)  # reaped, not a zombie
    await stream.close()  # safe to repeat


@pytest.mark.asyncio
async def test_a_process_that_ignores_the_terminate_is_killed_after_the_grace(
    tmp_path: Path,
) -> None:
    body = "trap '' TERM; while true; do sleep 0.05; done"
    transport = LogcatTransport(Endpoint(_adb(tmp_path, body)))
    stream = await transport.open_stream("s", "events", 1.0)
    pid = _pid(tmp_path)
    started = time.monotonic()
    await stream.close()
    assert time.monotonic() - started < 3
    assert _gone(pid)


@pytest.mark.asyncio
async def test_a_cancelled_close_still_ends_the_process(tmp_path: Path) -> None:
    transport = LogcatTransport(Endpoint(_adb(tmp_path, "exec sleep 60")))
    stream = await transport.open_stream("s", "events", 1.0)
    pid = _pid(tmp_path)
    closing = asyncio.ensure_future(stream.close())
    await asyncio.sleep(0)
    closing.cancel()
    with pytest.raises(asyncio.CancelledError):
        await closing
    await stream.close()
    assert _gone(pid)


@pytest.mark.asyncio
async def test_a_stream_ends_when_its_process_does(tmp_path: Path) -> None:
    body = "sleep 0.5; echo last; exit 255"
    transport = LogcatTransport(Endpoint(_adb(tmp_path, body)))
    stream = await transport.open_stream("s", "events", 1.0)
    try:
        assert [line async for line in stream.lines()] == ["last"]
    finally:
        await stream.close()


@pytest.mark.asyncio
async def test_a_line_is_read_without_its_line_end_and_a_bad_byte_is_replaced(
    tmp_path: Path,
) -> None:
    body = "printf 'a\\r\\n\\377b\\n'; exec sleep 60"
    transport = LogcatTransport(Endpoint(_adb(tmp_path, body)))
    stream = await transport.open_stream("s", "events", 1.0)
    try:
        lines = stream.lines()
        assert [await anext(lines), await anext(lines)] == ["a", "\ufffdb"]
    finally:
        await stream.close()


@pytest.mark.asyncio
async def test_a_line_past_the_limit_does_not_stop_the_stream(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bombarda.infrastructure.platforms.android.transport import logcat

    monkeypatch.setattr(logcat, "_LINE_LIMIT", 64)
    body = "head -c 500 /dev/zero | tr '\\0' x; echo; echo ok; exec sleep 60"
    transport = LogcatTransport(Endpoint(_adb(tmp_path, body)))
    stream = await transport.open_stream("s", "events", 1.0)
    try:
        seen = [line async for line in _until(stream.lines(), "ok")]
        assert seen[-1] == "ok"
        assert all(len(line) <= 64 for line in seen)
    finally:
        await stream.close()


@pytest.mark.asyncio
async def test_a_logcat_that_ends_at_once_is_a_device_that_cannot_be_reached(
    tmp_path: Path,
) -> None:
    transport = LogcatTransport(Endpoint(_adb(tmp_path, "exit 1")))
    with pytest.raises(DeviceUnavailable, match="ended at once"):
        await transport.open_stream("s", "events", 1.0)
    assert _gone(_pid(tmp_path))


@pytest.mark.asyncio
async def test_opening_a_stream_that_is_cancelled_ends_the_process(tmp_path: Path) -> None:
    transport = LogcatTransport(Endpoint(_adb(tmp_path, "exec sleep 60")))
    opening = asyncio.ensure_future(transport.open_stream("s", "events", 1.0))
    await asyncio.sleep(0.05)
    opening.cancel()
    with pytest.raises(asyncio.CancelledError):
        await opening
    assert _gone(_pid(tmp_path))


@pytest.mark.asyncio
async def test_there_is_no_stream_without_adb(tmp_path: Path) -> None:
    with pytest.raises(PortError, match="not found"):
        await LogcatTransport(Endpoint(None)).open_stream("s", "events", 1.0)


@pytest.mark.asyncio
async def test_an_adb_that_cannot_be_started_is_a_port_error(tmp_path: Path) -> None:
    transport = LogcatTransport(Endpoint(tmp_path / "missing"))
    with pytest.raises(PortError, match="could not be started"):
        await transport.open_stream("s", "events", 1.0)


@pytest.mark.asyncio
async def test_a_read_runs_adb_shell_and_returns_what_it_printed(tmp_path: Path) -> None:
    transport = LogcatTransport(Endpoint(_adb(tmp_path, "echo 1797704311.1; echo +0100")))
    read = await run_blocking(transport.device_date, "emulator-5554")
    assert (read.code, read.text) == (0, "1797704311.1\n+0100\n")
    assert (tmp_path / "arguments").read_text().splitlines()[6:] == [
        "shell",
        "date +%s.%N; date +%z",
    ]


@pytest.mark.parametrize(
    ("method", "command"),
    [
        ("process_list", "ps -A -o PID,NAME"),
        ("dropbox_anrs", "dumpsys dropbox --print data_app_anr"),
        ("exit_info", "dumpsys activity exit-info"),
    ],
)
@pytest.mark.asyncio
async def test_each_read_asks_for_one_fixed_command(
    tmp_path: Path, method: str, command: str
) -> None:
    transport = LogcatTransport(Endpoint(_adb(tmp_path, "exit 3")))
    read = await run_blocking(getattr(transport, method), "s")
    assert read.code == 3
    assert (tmp_path / "arguments").read_text().splitlines()[-1] == command


@pytest.mark.asyncio
async def test_a_read_that_does_not_answer_in_time_is_an_unreachable_device(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from bombarda.infrastructure.platforms.android.transport import logcat

    monkeypatch.setattr(logcat, "_READ_SECONDS", 0.2)
    transport = LogcatTransport(Endpoint(_adb(tmp_path, "exec sleep 60")))
    with pytest.raises(DeviceUnavailable, match="did not answer"):
        await run_blocking(transport.process_list, "s")
    assert _gone(_pid(tmp_path))


@pytest.mark.asyncio
async def test_a_cancelled_read_ends_its_program(tmp_path: Path) -> None:
    transport = LogcatTransport(Endpoint(_adb(tmp_path, "exec sleep 60")))
    reading = asyncio.ensure_future(run_blocking(transport.dropbox_anrs, "s"))
    await asyncio.to_thread(_pid, tmp_path)
    reading.cancel()
    with pytest.raises(asyncio.CancelledError):
        await reading
    assert _gone(_pid(tmp_path))


def test_a_read_without_adb_or_that_cannot_start_is_a_port_error(tmp_path: Path) -> None:
    with pytest.raises(PortError, match="not found"):
        LogcatTransport(Endpoint(None)).device_date("s")
    plain = tmp_path / "plain"
    plain.write_text("")
    with pytest.raises(PortError, match="could not be run"):
        LogcatTransport(Endpoint(plain)).device_date("s")


def test_the_server_is_asked_and_never_started() -> None:
    assert LogcatTransport(Endpoint(None)).server_answers() is True


def test_the_stand_in_is_executable(tmp_path: Path) -> None:
    assert os.access(_adb(tmp_path, "true"), os.X_OK)
