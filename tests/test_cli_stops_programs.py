# SPDX-License-Identifier: Apache-2.0
"""A stop signal ends the programs a command is running, and the command exits (ADR-0053)."""

import contextlib
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

# A program with a child, which write their ids to the file given as the argument.
_PROGRAM = (
    "import os, subprocess, sys, time; "
    "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']); "
    "open(sys.argv[1], 'w').write(f'{os.getpid()} {child.pid}'); time.sleep(60)"
)

_WORK = f"""
import sys
IDS = sys.argv[1]
from bombarda.infrastructure.platforms.android.transport.process import run_blocking, run_program

async def work():
    command = [sys.executable, "-c", {_PROGRAM!r}, IDS]
    await run_blocking(run_program, command, timeout=60)
"""

# The way a command runs its work (ADR-0038).
_RUN_ASYNC = (
    _WORK
    + """
import typer
from bombarda.cli.signals import run_async

try:
    run_async(work)
except typer.Exit as stop:  # what `typer` turns into the exit status of the process
    sys.exit(stop.exit_code)
"""
)

# The `doctor` command of the real application, whose one check runs the program (ADR-0055).
_DOCTOR = (
    _WORK
    + """
from bombarda import cli
from bombarda.cli import commands


class UseCase:
    async def run(self, state, choice, environ):
        await work()


commands.compose_doctor = lambda platforms, probe: UseCase()
commands.doctor_inputs = lambda config: (None, None)
sys.argv = ["bombarda", "doctor"]
cli.main()
"""
)


def _ids(path: Path) -> list[int]:
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        found = path.read_text().split() if path.exists() else []
        if len(found) == 2:
            return [int(pid) for pid in found]
        time.sleep(0.01)
    raise AssertionError("the program did not start")


def _ended(pid: int) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            return True
        if state == "Z":
            return True
        time.sleep(0.01)
    return False


@pytest.mark.parametrize(
    ("script", "number", "code"),
    [
        (_RUN_ASYNC, signal.SIGINT, 130),
        (_RUN_ASYNC, signal.SIGTERM, 143),
        (_DOCTOR, signal.SIGINT, 130),
        (_DOCTOR, signal.SIGTERM, 143),
        (_DOCTOR, signal.SIGHUP, 129),
    ],
    ids=[
        "run_async-SIGINT",
        "run_async-SIGTERM",
        "doctor-SIGINT",
        "doctor-SIGTERM",
        "doctor-SIGHUP",
    ],
)
def test_a_stop_signal_ends_the_program_and_the_command_exits(
    tmp_path: Path, script: str, number: signal.Signals, code: int
) -> None:
    pids = tmp_path / "pids"
    command = [sys.executable, "-c", script, str(pids)]
    with subprocess.Popen(
        command,
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        leader = child = None
        try:
            leader, child = _ids(pids)
            sent = time.monotonic()
            process.send_signal(number)
            process.communicate(timeout=10)
            seconds = time.monotonic() - sent
            # Looked at before the clean-up below, which would end them anyway.
            ended = (_ended(leader), _ended(child))
        finally:
            process.kill()
            for pid in (leader, child):
                if pid is not None:
                    with contextlib.suppress(ProcessLookupError):
                        os.kill(pid, signal.SIGKILL)

    assert process.returncode == code
    assert seconds < 5
    assert ended == (True, True)
