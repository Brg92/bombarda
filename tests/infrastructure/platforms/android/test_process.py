# SPDX-License-Identifier: Apache-2.0
"""Running and stopping programs, with real short-lived processes (ADR-0053). No device."""

import asyncio
import contextlib
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from bombarda.infrastructure.platforms.android.transport import process
from bombarda.infrastructure.platforms.android.transport.process import (
    ProgramRun,
    ProgramStopped,
    run_blocking,
    run_program,
    stop_group,
)

_GRACE = 0.2
# A program that has started, written its pids to the file and goes on sleeping.
_SLEEPER = "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)"
_IGNORES_TERM = (
    "import os, signal, sys, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
    "open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)"
)
_WITH_CHILD = (
    "import os, subprocess, sys, time; "
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
    "open(sys.argv[1], 'w').write(f'{os.getpid()} {child.pid}'); time.sleep(60)"
)


@pytest.fixture(autouse=True)
def _short_grace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(process, "GRACE_SECONDS", _GRACE)


def _python(code: str, pids: Path) -> list[str]:
    return [sys.executable, "-c", code, str(pids)]


def _pids(path: Path, count: int = 1) -> list[int]:
    """The ids a program wrote to a file, waiting until it has."""
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        found = path.read_text().split() if path.exists() else []
        if len(found) >= count:
            return [int(pid) for pid in found]
        time.sleep(0.01)
    raise AssertionError(f"{path.name} was not written")


async def _written(path: Path, count: int = 1) -> list[int]:
    return await asyncio.to_thread(_pids, path, count)


def _exists(pid: int) -> bool:
    return Path(f"/proc/{pid}").exists()


def _gone(pid: int) -> bool:
    """Whether the process has ended and, for one that is not ours, has at least died."""
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            return True
        if state == "Z":
            return True
        time.sleep(0.01)
    return False


def _kill_all(*pids: int) -> None:
    for pid in pids:
        with contextlib.suppress(ProcessLookupError):
            os.kill(pid, signal.SIGKILL)


async def _cancel_once_started(command: list[str], pids: Path, count: int = 1) -> float:
    """Cancel a run of a program that has written its ids; the seconds the cancel took."""
    task = asyncio.ensure_future(run_blocking(run_program, command, timeout=60))
    await _written(pids, count)
    started = time.monotonic()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    return time.monotonic() - started


def test_returns_the_exit_code_and_the_output_of_a_program_that_ends() -> None:
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"

    run = run_program([sys.executable, "-c", code], timeout=10)

    assert run == ProgramRun(3, b"out\n", b"err\n")
    assert not run.timed_out


def test_cuts_the_output_at_the_limit_and_can_discard_it() -> None:
    code = "print('x' * 100)"

    assert run_program([sys.executable, "-c", code], timeout=10, limit=5).stdout == b"xxxxx"
    assert run_program([sys.executable, "-c", code], timeout=10, capture=False).stdout == b""


def test_passes_the_environment_and_gives_no_input() -> None:
    code = "import os, sys; print(os.environ['NAME'], repr(sys.stdin.read()))"

    run = run_program([sys.executable, "-c", code], timeout=10, env={"NAME": "there"})

    assert run.stdout == b"there ''\n"


def test_raises_what_subprocess_run_raises() -> None:
    command = [sys.executable, "-c", "import sys; sys.exit(2)"]
    run = run_program(command, timeout=10)

    with pytest.raises(subprocess.CalledProcessError):
        run.check(command, 10)
    with pytest.raises(subprocess.TimeoutExpired):
        ProgramRun(None, b"", b"").check(command, 10)


def test_a_program_that_cannot_be_started_is_an_os_error(tmp_path: Path) -> None:
    with pytest.raises(OSError, match="missing"):
        run_program([str(tmp_path / "missing")], timeout=10)


def test_a_timeout_ends_the_program_and_what_it_started(tmp_path: Path) -> None:
    pids = tmp_path / "pids"

    run = run_program(_python(_WITH_CHILD, pids), timeout=0.5)

    leader, child = _pids(pids, 2)
    try:
        assert run.code is None
        assert _gone(leader)
        assert _gone(child)
    finally:
        _kill_all(leader, child)


@pytest.mark.asyncio
async def test_a_cancellation_ends_the_program_and_reaps_it(tmp_path: Path) -> None:
    pids = tmp_path / "pids"

    seconds = await _cancel_once_started(_python(_SLEEPER, pids), pids)

    (pid,) = _pids(pids)
    try:
        assert seconds < _GRACE + 2
        assert not _exists(pid)  # not even a zombie: it was reaped
    finally:
        _kill_all(pid)


@pytest.mark.asyncio
async def test_a_program_that_ignores_sigterm_is_killed_after_the_grace(tmp_path: Path) -> None:
    pids = tmp_path / "pids"

    seconds = await _cancel_once_started(_python(_IGNORES_TERM, pids), pids)

    (pid,) = _pids(pids)
    try:
        assert _GRACE <= seconds < _GRACE + 2
        assert not _exists(pid)
    finally:
        _kill_all(pid)


@pytest.mark.asyncio
async def test_a_cancellation_ends_what_the_program_started(tmp_path: Path) -> None:
    pids = tmp_path / "pids"

    await _cancel_once_started(_python(_WITH_CHILD, pids), pids, 2)

    leader, child = _pids(pids, 2)
    try:
        assert _gone(leader)
        assert _gone(child)
    finally:
        _kill_all(leader, child)


@pytest.mark.asyncio
async def test_a_cancelled_function_does_not_start_its_next_program(tmp_path: Path) -> None:
    pids = tmp_path / "pids"
    second = tmp_path / "second"
    ended: list[str] = []

    def both() -> None:
        try:
            run_program(_python(_SLEEPER, pids), timeout=60)
            run_program(_python(_SLEEPER, second), timeout=60)
        except ProgramStopped:
            ended.append("stopped")
            raise

    task = asyncio.ensure_future(run_blocking(both))
    await _written(pids)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    # The thread had ended when the cancellation went on, and the second program never started.
    assert ended == ["stopped"]
    assert not second.exists()


@pytest.mark.asyncio
async def test_a_cancellation_before_the_program_starts_starts_nothing(tmp_path: Path) -> None:
    marker = tmp_path / "marker"
    gate = threading.Event()

    def late() -> None:
        gate.wait(10)
        run_program(_python(_SLEEPER, marker), timeout=60)

    task = asyncio.ensure_future(run_blocking(late))
    await asyncio.sleep(0.05)
    task.cancel()
    asyncio.get_running_loop().call_later(0.1, gate.set)
    with pytest.raises(asyncio.CancelledError):
        await task

    assert not marker.exists()


@pytest.mark.asyncio
async def test_the_cancellation_goes_on_only_after_the_thread_has_ended(tmp_path: Path) -> None:
    pids = tmp_path / "pids"
    thread_ended = threading.Event()

    def work() -> None:
        try:
            run_program(_python(_SLEEPER, pids), timeout=60)
        finally:
            thread_ended.set()

    task = asyncio.ensure_future(run_blocking(work))
    await _written(pids)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert thread_ended.is_set()


def test_asyncio_run_returns_without_waiting_for_the_program(tmp_path: Path) -> None:
    pids = tmp_path / "pids"

    async def main() -> None:
        task = asyncio.ensure_future(run_blocking(run_program, _python(_SLEEPER, pids), timeout=60))
        await _written(pids)
        task.cancel()
        await task

    started = time.monotonic()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(main())

    try:
        assert time.monotonic() - started < _GRACE + 2
    finally:
        _kill_all(*_pids(pids))


@pytest.mark.asyncio
async def test_a_cancellation_leaves_no_stop_behind_for_the_next_call(tmp_path: Path) -> None:
    pids = tmp_path / "pids"
    await _cancel_once_started(_python(_SLEEPER, pids), pids)

    run = await run_blocking(run_program, [sys.executable, "-c", "print('again')"], timeout=10)

    assert run.stdout == b"again\n"
    _kill_all(*_pids(pids))


@pytest.mark.asyncio
async def test_run_blocking_returns_the_result_and_raises_the_error_of_the_function() -> None:
    def add(a: int, b: int = 0) -> int:
        return a + b

    def fails() -> None:
        raise ValueError("no")

    assert await run_blocking(add, 1, b=2) == 3
    with pytest.raises(ValueError, match="no"):
        await run_blocking(fails)


def test_the_exit_code_of_a_leader_that_ends_first_survives_the_group_kill(tmp_path: Path) -> None:
    pids = tmp_path / "pids"
    # The leader exits 3 on SIGTERM; its child ignores SIGTERM and is still alive then.
    script = f'trap \'exit 3\' TERM\n(trap "" TERM; exec sleep 60) & echo $! > "{pids}"\nwait\n'
    child = None
    leader = subprocess.Popen(["/bin/sh", "-c", script], start_new_session=True)
    try:
        (child,) = _pids(pids)
        time.sleep(0.1)  # the leader waits for its child

        code = stop_group(leader, _GRACE)

        assert code == 3  # not 0, which is what a process reaped by someone else reports
        assert _gone(child)
    finally:
        if leader.poll() is None:
            leader.kill()
        if child is not None:
            _kill_all(child)


def test_without_a_group_only_the_program_is_signalled(tmp_path: Path) -> None:
    pids = tmp_path / "pids"
    code = (
        "import os, subprocess, sys, time; "
        "child = subprocess.Popen("
        "[sys.executable, '-c', 'import time; time.sleep(60)'], start_new_session=True); "
        "open(sys.argv[1], 'w').write(f'{os.getpid()} {child.pid}'); time.sleep(60)"
    )
    leader = subprocess.Popen(_python(code, pids))
    leader_pid, child = _pids(pids, 2)
    try:
        assert stop_group(leader, _GRACE, group=False) == -15
        assert _gone(leader_pid)
        assert not _gone_quickly(child)  # a process of another session stays
    finally:
        _kill_all(child)


def _gone_quickly(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except OSError:
        return True
