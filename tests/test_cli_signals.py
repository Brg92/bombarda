# SPDX-License-Identifier: Apache-2.0
"""The asynchronous work of a command: its logging and the stop signals (ADR-0038)."""

import asyncio
import contextlib
import logging
import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Generator
from pathlib import Path

import pytest
import typer

from bombarda.application.session_device import session_device
from bombarda.cli.signals import StopSwitch, run_async
from bombarda.domain.errors import PortError
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher

_SIGNALS = pytest.mark.parametrize(
    ("number", "code"),
    [(signal.SIGHUP, 129), (signal.SIGINT, 130), (signal.SIGTERM, 143)],
    ids=["SIGHUP", "SIGINT", "SIGTERM"],
)


@pytest.fixture(autouse=True)
def default_handlers() -> Generator[None]:
    """The handlers of a process started from a shell, restored after the test."""
    defaults = {
        signal.SIGHUP: signal.SIG_DFL,
        signal.SIGINT: signal.default_int_handler,
        signal.SIGTERM: signal.SIG_DFL,
    }
    previous = {number: signal.signal(number, handler) for number, handler in defaults.items()}
    yield
    for number, handler in previous.items():
        signal.signal(number, handler)


async def _until_cancelled() -> None:
    # Ends at once when the work is cancelled, and fails the test when it is not.
    await asyncio.sleep(10)
    raise AssertionError("the work was not cancelled")


def _handlers() -> list[object]:
    return [signal.getsignal(number) for number in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)]


def test_returns_the_result_and_restores_the_handlers() -> None:
    async def work() -> str:
        return "done"

    before = _handlers()

    assert run_async(work) == "done"
    assert _handlers() == before


@_SIGNALS
def test_a_signal_stops_an_owned_emulator_and_sets_the_exit_code(
    number: signal.Signals, code: int, capsys: pytest.CaptureFixture[str]
) -> None:
    launcher = FakeEmulatorLauncher(FakeDevice(device_info("emulator-5554")))

    async def work() -> None:
        async with session_device(FakeDeviceDriver(launcher.emulator), launcher):
            os.kill(os.getpid(), number)
            await _until_cancelled()

    before = _handlers()

    with pytest.raises(typer.Exit) as raised:
        run_async(work)

    assert raised.value.exit_code == code
    assert (launcher.starts, launcher.stops) == (1, 1)
    assert capsys.readouterr().err.endswith(f"Interrupted by {number.name}\n")
    assert _handlers() == before


@_SIGNALS
def test_a_second_signal_does_not_cut_the_teardown_short(number: signal.Signals, code: int) -> None:
    torn_down: list[bool] = []

    async def work() -> None:
        try:
            os.kill(os.getpid(), number)
            await _until_cancelled()
        finally:
            for again in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                os.kill(os.getpid(), again)
                await asyncio.sleep(0.01)
            torn_down.append(True)

    with pytest.raises(typer.Exit) as raised:
        run_async(work)

    assert raised.value.exit_code == code
    assert torn_down == [True]


@_SIGNALS
def test_a_signal_while_a_task_of_the_work_still_stops_does_not_end_the_process(
    number: signal.Signals, code: int
) -> None:
    finished = threading.Event()

    def stop_the_program() -> None:
        time.sleep(0.5)
        finished.set()

    async def stops_slowly() -> None:
        thread = asyncio.get_running_loop().run_in_executor(None, stop_the_program)
        try:
            await asyncio.shield(thread)
        except asyncio.CancelledError:
            threading.Timer(0.2, os.kill, (os.getpid(), number)).start()
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait({thread})
            raise

    async def work() -> None:
        threading.Timer(0.05, os.kill, (os.getpid(), number)).start()
        # The other task is cancelled and ends first, which ends the work while this one stops.
        await asyncio.gather(stops_slowly(), _until_cancelled())

    before = _handlers()

    with pytest.raises(typer.Exit) as raised:
        run_async(work)

    assert raised.value.exit_code == code
    assert finished.is_set()
    assert _handlers() == before


def test_a_signal_wins_over_an_error_of_the_teardown(capsys: pytest.CaptureFixture[str]) -> None:
    async def work() -> None:
        try:
            os.kill(os.getpid(), signal.SIGTERM)
            await _until_cancelled()
        finally:
            raise PortError("the emulator\nwould not stop")

    with pytest.raises(typer.Exit) as raised:
        run_async(work)

    assert raised.value.exit_code == 143
    assert capsys.readouterr().err == (
        "Error: the emulator\\nwould not stop\nInterrupted by SIGTERM\n"
    )


def test_a_signal_wins_over_a_result() -> None:
    async def work() -> str:
        os.kill(os.getpid(), signal.SIGTERM)
        try:
            await _until_cancelled()
        except asyncio.CancelledError:
            return "done anyway"
        return "done"

    with pytest.raises(typer.Exit) as raised:
        run_async(work)

    assert raised.value.exit_code == 143


@pytest.mark.parametrize("error", [PortError("gone"), RuntimeError("a bug")])
def test_an_error_without_a_signal_is_not_swallowed(error: Exception) -> None:
    async def work() -> None:
        raise error

    with pytest.raises(type(error), match=str(error)):
        run_async(work)


def test_a_cancellation_without_a_signal_is_not_swallowed() -> None:
    async def work() -> None:
        raise asyncio.CancelledError

    with pytest.raises(asyncio.CancelledError):
        run_async(work)


@_SIGNALS
def test_a_signal_that_is_taken_care_of_does_not_cancel_the_work(
    number: signal.Signals, code: int
) -> None:
    switch = StopSwitch()
    stops: list[int] = []

    async def work() -> None:
        with switch.bound(lambda: stops.append(len(stops))):
            os.kill(os.getpid(), number)
            await asyncio.sleep(0.01)
            os.kill(os.getpid(), signal.SIGTERM)
            await asyncio.sleep(0.01)

    with pytest.raises(typer.Exit) as raised:
        run_async(work, on_stop=switch)

    assert raised.value.exit_code == code  # of the first signal
    assert stops == [0, 1]


def test_with_nothing_bound_a_signal_cancels_the_work_and_a_later_one_does_nothing() -> None:
    switch = StopSwitch()
    torn_down: list[bool] = []

    async def work() -> None:
        with switch.bound(lambda: None):
            pass
        try:
            os.kill(os.getpid(), signal.SIGINT)
            await _until_cancelled()
        finally:
            os.kill(os.getpid(), signal.SIGINT)
            await asyncio.sleep(0.01)
            torn_down.append(True)

    with pytest.raises(typer.Exit):
        run_async(work, on_stop=switch)

    assert torn_down == [True]


def test_an_ignored_signal_stays_ignored() -> None:
    signal.signal(signal.SIGHUP, signal.SIG_IGN)  # as under `nohup`

    async def work() -> str:
        os.kill(os.getpid(), signal.SIGHUP)
        await asyncio.sleep(0.01)
        return "done"

    assert run_async(work) == "done"
    assert signal.getsignal(signal.SIGHUP) is signal.SIG_IGN


def test_a_terminal_that_is_gone_does_not_change_the_exit_code(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise OSError("input/output error")

    monkeypatch.setattr(typer, "echo", broken)

    async def work() -> None:
        os.kill(os.getpid(), signal.SIGHUP)
        await _until_cancelled()

    with pytest.raises(typer.Exit) as raised:
        run_async(work)

    assert raised.value.exit_code == 129


def test_warnings_and_what_bombarda_reports_go_to_stderr_one_line_each(
    capsys: pytest.CaptureFixture[str],
) -> None:
    ours, theirs = logging.getLogger("bombarda.example"), logging.getLogger("elsewhere")

    async def work() -> None:
        ours.debug("not shown")
        ours.info("starting\nthe emulator")
        theirs.info("not shown")
        try:
            raise ValueError("hidden")
        except ValueError:
            theirs.warning("careful", exc_info=True)
        theirs.error("failed")

    handlers, level = list(logging.getLogger().handlers), logging.getLogger("bombarda").level

    run_async(work)

    assert capsys.readouterr().err == ("starting\\nthe emulator\nWarning: careful\nError: failed\n")
    assert logging.getLogger().handlers == handlers
    assert logging.getLogger("bombarda").level == level


# A `run` whose emulator takes long to boot, over fakes, in a process of its own.
_BOOTING = """
import asyncio
from bombarda import cli
from bombarda.cli import commands
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.emulator_launcher import FakeEmulatorLauncher
from tests.fakes.platform import FakePlatformFactory


class Booting(FakeEmulatorLauncher):
    async def start(self):
        print("booting", flush=True)
        try:
            await asyncio.sleep(30)
        finally:
            print("emulator stopped", flush=True)
        raise AssertionError("not interrupted")


factory = FakePlatformFactory(launcher=Booting(FakeDevice(device_info("emulator-5554"))))
compose = commands.compose
commands.compose = lambda options: compose(options, {"android": lambda settings: factory})
cli.app()
"""


@_SIGNALS
def test_a_run_that_is_signalled_exits_128_plus_the_signal(
    number: signal.Signals, code: int
) -> None:
    command = [sys.executable, "-c", _BOOTING, "-p", "com.example.app", "--blind"]
    with subprocess.Popen(
        command,
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            assert process.stdout is not None
            while (line := process.stdout.readline()) != "booting\n":
                assert line, "the run ended before it booted an emulator"
            process.send_signal(number)
            stdout, stderr = process.communicate(timeout=20)
        finally:
            process.kill()

    assert process.returncode == code, stderr
    assert stdout == "emulator stopped\n"
    assert stderr.endswith(f"Interrupted by {number.name}\n")


def test_a_run_whose_terminal_is_gone_still_exits_128_plus_the_signal() -> None:
    command = [sys.executable, "-c", _BOOTING, "-p", "com.example.app", "--blind"]
    with subprocess.Popen(
        command,
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            assert process.stdout is not None
            assert process.stderr is not None
            while (line := process.stdout.readline()) != "booting\n":
                assert line, "the run ended before it booted an emulator"
            process.stderr.close()  # what is written to it now fails, as on a closed terminal
            process.send_signal(signal.SIGHUP)
            stopped = process.stdout.read()
            code = process.wait(timeout=20)
        finally:
            process.kill()

    assert code == 129
    assert stopped == "emulator stopped\n"
