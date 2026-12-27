# SPDX-License-Identifier: Apache-2.0
"""How the Android transport runs a program or a blocking call, and stops it (ADR-0053).

`run_program` blocks: it starts the program in a session of its own, waits for it and returns
how it ended. When the time is up, or when the task that awaits `run_blocking` is cancelled, the
program and everything it started are asked to end (SIGTERM), killed after a short grace
(SIGKILL) and reaped, so that no worker thread outlives the cancellation. Call a function that
runs programs with `run_blocking` and not with `asyncio.to_thread`.

The same stop reaches the sockets (ADR-0058): a call made with `run_blocking` registers each
connection with `watch_socket`, and a stop shuts it down, so that a blocked read returns at once.
"""

import asyncio
import contextlib
import contextvars
import enum
import functools
import logging
import os
import signal
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import IO, Any, ParamSpec, TypeVar

# Between SIGTERM and SIGKILL. A program gets no more, whatever it is.
GRACE_SECONDS = 2.0
# How long to wait for the exit status of a process that was killed.
REAP_SECONDS = 5.0
# How long the bridge waits for the thread beyond the grace and the reap.
_MARGIN_SECONDS = 1.0
_POLL_SECONDS = 0.02

_logger = logging.getLogger(__name__)

_P = ParamSpec("_P")
_T = TypeVar("_T")


class _StopRequest(threading.Event):
    """The stop of one `run_blocking` call, with the sockets that it has to shut down."""

    def __init__(self) -> None:
        super().__init__()
        self._lock = threading.Lock()
        self._sockets: list[socket.socket] = []

    def watch(self, connection: socket.socket) -> None:
        with self._lock:
            self._sockets.append(connection)
            if self.is_set():
                _shut_down(connection)

    def set(self) -> None:
        with self._lock:
            super().set()
            for connection in self._sockets:
                _shut_down(connection)

    def close_sockets(self) -> None:
        """Close what was shut down. Only once the thread of the call has ended."""
        # `adbutils` leaves a connection open when a read on it fails.
        with self._lock:
            for connection in self._sockets:
                connection.close()
            self._sockets.clear()


def _shut_down(connection: socket.socket) -> None:
    # Shut down, not closed: a thread may be reading it. A closed one raises `OSError`.
    with contextlib.suppress(OSError):
        connection.shutdown(socket.SHUT_RDWR)


# Set for the thread of `run_blocking`, which `asyncio.to_thread` would copy the same way.
_stop_request: contextvars.ContextVar[_StopRequest | None] = contextvars.ContextVar(
    "bombarda_stop_request", default=None
)


class ProgramStopped(Exception):
    """A program or a call was not started, or was ended, as the session is being cancelled."""


def check_not_stopped() -> None:
    """Raise `ProgramStopped` when the `run_blocking` call of this thread has been stopped."""
    stop = _stop_request.get()
    if stop is not None and stop.is_set():
        raise ProgramStopped("a stop was requested")


def watch_socket(connection: socket.socket) -> None:
    """Shut `connection` down if the `run_blocking` call of this thread is stopped.

    Raises `ProgramStopped` when it already was. Outside `run_blocking` it does nothing.
    """
    stop = _stop_request.get()
    if stop is not None:
        stop.watch(connection)
    check_not_stopped()


@dataclass(frozen=True)
class ProgramRun:
    """How one run of a program ended; no `code` when it did not finish in time."""

    code: int | None
    stdout: bytes
    stderr: bytes

    @property
    def timed_out(self) -> bool:
        return self.code is None

    def raise_if_timed_out(self, command: Sequence[str], timeout: float) -> None:
        """Raise what `subprocess.run` raises when the time is up."""
        if self.code is None:
            raise subprocess.TimeoutExpired(list(command), timeout)

    def check(self, command: Sequence[str], timeout: float) -> None:
        """Raise what `subprocess.run(..., check=True)` raises: a timeout or a failure."""
        self.raise_if_timed_out(command, timeout)
        if self.code:
            raise subprocess.CalledProcessError(self.code, list(command))


def run_program(
    command: Sequence[str],
    *,
    timeout: float,
    env: Mapping[str, str] | None = None,
    limit: int | None = None,
    capture: bool = True,
    own_session: bool = True,
    grace: float | None = None,
) -> ProgramRun:
    """Run a program with no input and wait for it, at most `timeout` seconds.

    Its output goes to files and not to pipes, read after it has ended, `limit` bytes of each
    at most: a process it starts and leaves behind would hold a pipe open and keep the call
    waiting. With `capture=False` the output is discarded.

    `own_session` starts it in a session of its own, which a stop signals as a group. Leave it
    off for a program that starts something that must survive it, such as the adb server: then
    only the program itself is signalled.

    Raises `OSError` or `ValueError` when it cannot be started, and `ProgramStopped` when the
    task that awaits `run_blocking` is cancelled, after the program has been ended.
    """
    stop = _stop_request.get()
    check_not_stopped()
    grace = GRACE_SECONDS if grace is None else grace
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        process = subprocess.Popen(
            list(command),
            env=None if env is None else dict(env),
            stdin=subprocess.DEVNULL,
            stdout=out if capture else subprocess.DEVNULL,
            stderr=err if capture else subprocess.DEVNULL,
            start_new_session=own_session,
        )
        try:
            ended = _wait(process.pid, time.monotonic() + timeout, stop)
        except BaseException:
            stop_group(process, grace, group=own_session)
            raise
        if ended is _Ended.STOPPED:
            stop_group(process, grace, group=own_session)
            raise ProgramStopped(f"{command[0]} was stopped")
        if ended is _Ended.TIMEOUT:
            stop_group(process, grace, group=own_session)
            code = None
        else:
            code = process.wait()
        return ProgramRun(code, _read(out, limit), _read(err, limit))


def stop_group(
    process: "subprocess.Popen[bytes]", grace: float | None = None, *, group: bool = True
) -> int | None:
    """End a process that is running, and what it started; its exit code, once it is reaped.

    SIGTERM first, and SIGKILL after `grace` seconds if it is still running. With `group` the
    signals go to the process group, which is the process's own only when it was started with
    `start_new_session=True`, and the group is killed whenever the leader has ended: a child
    that ignored SIGTERM goes with it. The leader is reaped last, with `Popen.wait`, so that its
    id cannot be reused while the group is signalled and its exit code is its own. `None` when
    it could not be reaped in time.
    """
    grace = GRACE_SECONDS if grace is None else grace
    _send(process, signal.SIGTERM, group)
    _wait_for_end(process.pid, grace)
    if group or not _has_ended(process.pid):
        _send(process, signal.SIGKILL, group)
    try:
        return process.wait(REAP_SECONDS)
    except subprocess.TimeoutExpired:
        _logger.warning("process %d could not be reaped", process.pid)
        return None


async def run_blocking(function: Callable[_P, _T], /, *args: _P.args, **kwargs: _P.kwargs) -> _T:
    """Run a blocking function; end its programs and sockets if the awaiting task is cancelled.

    A stop reaches every `run_program` the function calls, now or later, and the function ends
    with `ProgramStopped` instead of starting the next one, and every socket it gave to
    `watch_socket` is shut down. The cancellation goes on only once
    the thread has ended, so that `asyncio.run` never waits on it, or after the bound if the
    thread does not end. Nothing is mapped or logged for the cancellation itself.
    """
    stop = _StopRequest()
    context = contextvars.copy_context()
    context.run(_stop_request.set, stop)
    future = asyncio.get_running_loop().run_in_executor(
        None, functools.partial(context.run, functools.partial(function, *args, **kwargs))
    )
    future.add_done_callback(_forget_result)
    try:
        return await asyncio.shield(future)
    except asyncio.CancelledError:
        stop.set()
        bound = GRACE_SECONDS + REAP_SECONDS + _MARGIN_SECONDS
        done, _ = await asyncio.wait({future}, timeout=bound)
        if done:
            stop.close_sockets()
        else:
            _logger.warning("a call did not end within %.0f s of the stop", bound)
        raise


def _forget_result(future: "asyncio.Future[Any]") -> None:
    """Read the outcome of a run whose task was cancelled, so that it is not reported."""
    if not future.cancelled():
        future.exception()


class _Ended(enum.Enum):
    """How a wait for a program ended."""

    EXITED = enum.auto()
    TIMEOUT = enum.auto()
    STOPPED = enum.auto()


def _wait(pid: int, deadline: float, stop: threading.Event | None) -> _Ended:
    while True:
        if _has_ended(pid):
            return _Ended.EXITED
        if stop is not None and stop.is_set():
            return _Ended.STOPPED
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return _Ended.TIMEOUT
        pause = min(_POLL_SECONDS, remaining)
        if stop is None:
            time.sleep(pause)
        else:
            stop.wait(pause)


def _has_ended(pid: int) -> bool:
    """Whether the child has ended, without reaping it: its id stays ours until `Popen.wait`."""
    try:
        return os.waitid(os.P_PID, pid, os.WEXITED | os.WNOHANG | os.WNOWAIT) is not None
    except ChildProcessError:
        return True


def _wait_for_end(pid: int, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while not _has_ended(pid) and time.monotonic() < deadline:
        time.sleep(_POLL_SECONDS)


def _send(process: "subprocess.Popen[bytes]", number: signal.Signals, group: bool) -> None:
    if process.returncode is not None:  # reaped: its id may belong to another process now
        return
    try:
        if group:
            os.killpg(process.pid, number)
        else:
            os.kill(process.pid, number)
    except ProcessLookupError:
        pass


def _read(output: IO[bytes], limit: int | None) -> bytes:
    output.seek(0)
    return output.read() if limit is None else output.read(limit)
