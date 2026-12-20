# SPDX-License-Identifier: Apache-2.0
"""The programs of the crash sentinel: `adb logcat` streams and `adb shell` reads (ADR-0050).

No parsing and no decisions (ADR-0019). A read is one run of `adb shell` through
`process.run_program`, called with `run_blocking` by whoever awaits it, so that a cancellation
ends it (ADR-0053). A stream is a program that never ends by itself, so it is started with
`asyncio.create_subprocess_exec` in a session of its own, and stopped the way ADR-0053 b stops
any program: SIGTERM to its group, SIGKILL after the grace, then reaped. The system `adb` is the
only one used and the server is never started or restarted here (ADR-0031, ADR-0033).
"""

import asyncio
import contextlib
import math
import os
import signal
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass
from typing import Protocol

from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.text import one_line
from bombarda.infrastructure.platforms.android.transport import process as programs
from bombarda.infrastructure.platforms.android.transport.process import run_program

# Longer than a device takes to answer; the answer is given up after it.
_READ_SECONDS = 15.0
# More than any dump takes; the rest is cut.
_READ_BYTES = 8 * 1024 * 1024
# A `logcat` that is going to fail (no device, unauthorized, offline) does so at once.
_START_CHECK_SECONDS = 0.3
# The longest line of a stream; a longer one is cut by the reader and read as several.
_LINE_LIMIT = 1 << 20


class AdbEndpoint(Protocol):
    """What the transport needs of the adb server: where it is, whether it answers, the binary."""

    @property
    def server_host(self) -> str: ...
    @property
    def server_port(self) -> int: ...
    def server_answers(self) -> bool: ...
    def system_adb(self) -> str | None: ...


@dataclass(frozen=True)
class ShellRead:
    """What one `adb shell` read printed, and the exit code of `adb`."""

    code: int
    text: str


class LogcatStream:
    """One running `logcat`. It ends when the process does."""

    def __init__(self, process: asyncio.subprocess.Process) -> None:
        self._process = process
        self._closing: asyncio.Future[None] | None = None

    async def lines(self) -> AsyncIterator[str]:
        """The lines of the stream, until it ends."""
        stdout = self._process.stdout
        if stdout is None:  # pragma: no cover - the pipe is requested at the start
            return
        while True:
            try:
                raw = await stdout.readline()
            except (ValueError, asyncio.LimitOverrunError):
                # A line past the limit: drop what was read and go on with the next.
                continue
            if not raw:
                return
            yield raw.decode(errors="replace").rstrip("\r\n")

    async def close(self) -> None:
        """Terminate the process, kill it after a short grace and reap it; safe to repeat."""
        if self._closing is None:
            self._closing = asyncio.ensure_future(self._stop())
        # Shielded: a cancelled caller does not leave the process half-stopped.
        await asyncio.shield(self._closing)

    async def _stop(self) -> None:
        child = self._process
        try:
            if child.returncode is None:
                self._signal(signal.SIGTERM)
                with contextlib.suppress(TimeoutError):
                    await asyncio.wait_for(child.wait(), programs.GRACE_SECONDS)
            self._signal(signal.SIGKILL)
            await asyncio.wait_for(child.wait(), programs.REAP_SECONDS)
        except TimeoutError:  # pragma: no cover - SIGKILL is not ignored
            pass
        finally:
            self._signal(signal.SIGKILL)

    def _signal(self, number: signal.Signals) -> None:
        # Never after the status is read: the id may belong to another process by then.
        if self._process.returncode is not None:
            return
        with contextlib.suppress(ProcessLookupError):
            os.killpg(self._process.pid, number)


class LogcatTransport:
    """The calls of the crash sentinel to the device, through the `adb` of the host."""

    def __init__(self, adb: AdbEndpoint) -> None:
        self._adb = adb

    def server_answers(self) -> bool:
        """Whether the adb server answers. Blocks; it never starts the server."""
        return self._adb.server_answers()

    async def open_stream(self, serial: str, buffers: str, since: float) -> LogcatStream:
        """Start `logcat` on the buffers from `since` (seconds since 1970 on the device).

        Raises `DeviceUnavailable` when the process ends at once, as it does for a device that
        is not there, and `PortError` when there is no `adb` or it cannot be started.
        """
        command = [
            *self._command(serial),
            "logcat",
            "-v",
            "threadtime",
            "-v",
            "epoch",
            "-T",
            f"{math.floor(since * 1000) / 1000:.3f}",
            "-b",
            buffers,
        ]
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
                start_new_session=True,
                limit=_LINE_LIMIT,
            )
        except (OSError, ValueError) as error:
            raise PortError(f"logcat could not be started: {one_line(str(error))}") from error
        stream = LogcatStream(process)
        try:
            await asyncio.wait_for(asyncio.shield(process.wait()), _START_CHECK_SECONDS)
        except TimeoutError:
            return stream  # still running: capture is on
        except BaseException:
            await stream.close()
            raise
        await stream.close()
        raise DeviceUnavailable(
            f"logcat of device {one_line(serial)} ended at once with status {process.returncode}"
        )

    def device_date(self, serial: str) -> ShellRead:
        """The clock of the device: seconds since 1970 with nanoseconds, then its zone offset."""
        return self._shell(serial, "date +%s.%N; date +%z")

    def process_list(self, serial: str) -> ShellRead:
        """The PID and the name of every process."""
        return self._shell(serial, "ps -A -o PID,NAME")

    def dropbox_anrs(self, serial: str) -> ShellRead:
        """The ANR entries of the system's dropbox."""
        return self._shell(serial, "dumpsys dropbox --print data_app_anr")

    def exit_info(self, serial: str) -> ShellRead:
        """Why each process of each app ended last; an old device answers with a usage error."""
        return self._shell(serial, "dumpsys activity exit-info")

    def _command(self, serial: str) -> list[str]:
        adb = self._adb.system_adb()
        if adb is None:
            raise PortError("adb was not found on PATH")
        return [
            adb,
            "-H",
            self._adb.server_host,
            "-P",
            str(self._adb.server_port),
            "-s",
            serial,
        ]

    def _shell(self, serial: str, remote: str) -> ShellRead:
        """Run one command on the device. Call it with `run_blocking` (ADR-0053)."""
        command: Sequence[str] = [*self._command(serial), "shell", remote]
        try:
            run = run_program(command, timeout=_READ_SECONDS, limit=_READ_BYTES)
        except (OSError, ValueError) as error:
            raise PortError(f"adb could not be run: {one_line(str(error))}") from error
        if run.code is None:
            raise DeviceUnavailable(f"device {one_line(serial)} did not answer in time")
        return ShellRead(run.code, run.stdout.decode(errors="replace"))
