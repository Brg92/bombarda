# SPDX-License-Identifier: Apache-2.0
"""Reading the answers of the user without blocking the stop signals (ADR-0043 d)."""

import asyncio
import os
import select
import signal
import subprocess
import sys
import threading
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path

import pytest
import typer

from bombarda.application.session_device import session_device
from bombarda.cli.interactive import LineReader
from bombarda.cli.signals import run_async
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher

_SIGNAL_NUMBERS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)


@dataclass
class _Terminal:
    keyboard: int  # what is written here is typed
    descriptor: int  # what the program reads

    def type(self, text: bytes) -> None:
        os.write(self.keyboard, text)


@pytest.fixture
def terminal() -> Generator[_Terminal]:
    """A pseudo-terminal in canonical mode, as a shell gives it to a program."""
    keyboard, descriptor = os.openpty()
    try:
        yield _Terminal(keyboard, descriptor)
    finally:
        os.close(descriptor)
        os.close(keyboard)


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


async def _next_line(reader: LineReader) -> str | None:
    # In the same task, so that what is scheduled before the call runs once the reader waits.
    async with asyncio.timeout(10):
        return await reader.read_line()


def _read(terminal: _Terminal, typed: bytes, lines: int = 1) -> list[str | None]:
    async def work() -> list[str | None]:
        reader = LineReader(terminal.descriptor)
        terminal.type(typed)
        return [await _next_line(reader) for _ in range(lines)]

    return asyncio.run(work())


def test_a_line_is_read_without_its_end(terminal: _Terminal) -> None:
    assert _read(terminal, b"com.example.app\n") == ["com.example.app"]


def test_lines_typed_ahead_are_kept_for_the_next_prompts(terminal: _Terminal) -> None:
    assert _read(terminal, b"1\n2\n", lines=2) == ["1", "2"]


@pytest.mark.parametrize("typed", [b"\x04", b"com\x04\x04"], ids=["empty-line", "after-text"])
def test_ctrl_d_ends_the_input(terminal: _Terminal, typed: bytes) -> None:
    assert _read(terminal, typed) == [None]


def test_what_follows_a_line_and_a_character_cut_in_two_are_kept() -> None:
    reading, writing = os.pipe()

    async def work() -> list[str | None]:
        reader = LineReader(reading)
        os.write(writing, b"first\ncaf\xc3")
        lines = [await _next_line(reader)]
        asyncio.get_running_loop().call_soon(os.write, writing, b"\xa9\n")
        return [*lines, await _next_line(reader)]

    try:
        assert asyncio.run(work()) == ["first", "café"]
    finally:
        os.close(reading)
        os.close(writing)


def test_bytes_that_are_not_utf_8_do_not_stop_the_reading(terminal: _Terminal) -> None:
    assert _read(terminal, b"a\xffb\n") == ["a�b"]


def test_a_read_that_would_block_waits_again(
    terminal: _Terminal, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = os.read
    refused: list[BlockingIOError] = []

    def block_once(descriptor: int, size: int) -> bytes:
        if descriptor == terminal.descriptor and not refused:
            refused.append(BlockingIOError())
            raise refused[0]
        return read(descriptor, size)

    monkeypatch.setattr(os, "read", block_once)

    assert _read(terminal, b"1\n") == ["1"]
    assert refused


def test_a_terminal_that_cannot_be_read_ends_the_input(
    terminal: _Terminal, monkeypatch: pytest.MonkeyPatch
) -> None:
    read = os.read

    def gone(descriptor: int, size: int) -> bytes:
        if descriptor == terminal.descriptor:
            raise OSError("input/output error")
        return read(descriptor, size)

    monkeypatch.setattr(os, "read", gone)

    assert _read(terminal, b"1\n") == [None]


@pytest.mark.parametrize(
    ("number", "code"),
    [(signal.SIGHUP, 129), (signal.SIGINT, 130), (signal.SIGTERM, 143)],
    ids=["SIGHUP", "SIGINT", "SIGTERM"],
)
def test_a_signal_at_a_prompt_cancels_it_and_runs_the_teardown(
    terminal: _Terminal,
    number: signal.Signals,
    code: int,
    capsys: pytest.CaptureFixture[str],
) -> None:
    launcher = FakeEmulatorLauncher(FakeDevice(device_info("emulator-5554")))
    leftover: list[bool] = []

    async def work() -> None:
        loop = asyncio.get_running_loop()
        try:
            async with session_device(FakeDeviceDriver(), launcher):
                # Runs once the prompt waits: nothing is typed, only the signal ends it.
                loop.call_soon(os.kill, os.getpid(), number)
                await _next_line(LineReader(terminal.descriptor))
        finally:
            leftover.append(loop.remove_reader(terminal.descriptor))

    handlers = [signal.getsignal(each) for each in _SIGNAL_NUMBERS]
    threads = threading.enumerate()

    with pytest.raises(typer.Exit) as raised:
        run_async(work)

    assert raised.value.exit_code == code
    assert (launcher.starts, launcher.stops) == (1, 1)
    assert leftover == [False]
    assert threading.enumerate() == threads
    assert [signal.getsignal(each) for each in _SIGNAL_NUMBERS] == handlers
    assert capsys.readouterr().err.endswith(f"Interrupted by {number.name}\n")


# A `run` over fakes that starts an emulator and asks for one of its apps, in a process of its
# own whose controlling terminal is the pseudo-terminal.
_ASKING = """
import fcntl
import termios
from bombarda import cli
from bombarda.cli import commands
from bombarda.domain.identity import PackageName
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher
from tests.fakes.platform import FakePlatformFactory


class Telling(FakeEmulatorLauncher):
    async def start(self):
        running = await super().start()
        stop = running.stop

        async def told():
            await stop()
            print(f"emulator stopped {self.stops} time", flush=True)

        running.stop = told
        return running


fcntl.ioctl(0, termios.TIOCSCTTY, 0)
emulator = FakeDevice(device_info("emulator-5554"), apps=[PackageName("com.example.app")])
factory = FakePlatformFactory(FakeDeviceDriver(emulator), Telling(emulator))
compose = commands.compose
commands.compose = lambda options: compose(options, {"android": lambda settings: factory})
cli.app()
"""


def _screen(keyboard: int, until: bytes | None = None) -> bytes:
    """What the program writes to the terminal, up to `until` or to its end."""
    shown = b""
    while until is None or until not in shown:
        ready, _, _ = select.select([keyboard], [], [], 20)
        assert ready, f"nothing more was written after {shown!r}"
        try:
            written = os.read(keyboard, 4096)
        except OSError:  # the program ended and closed its side
            written = b""
        if not written:
            assert until is None, f"the program ended after {shown!r}"
            break
        shown += written
    return shown


def _at_the_prompt(
    answer: Callable[[int, "subprocess.Popen[bytes]"], object],
) -> tuple[int, str, str]:
    """Run until the app is asked for, `answer`, and return the status, the rest and stderr."""
    keyboard, descriptor = os.openpty()
    try:
        with subprocess.Popen(
            [sys.executable, "-c", _ASKING, "--blind"],
            cwd=Path(__file__).resolve().parents[1],
            stdin=descriptor,
            stdout=descriptor,
            stderr=subprocess.PIPE,
            start_new_session=True,
        ) as process:
            os.close(descriptor)
            try:
                _screen(keyboard, until=b"App [1-1]: ")
                answer(keyboard, process)
                shown = _screen(keyboard)
                _, errors = process.communicate(timeout=20)
            finally:
                process.kill()
    finally:
        os.close(keyboard)
    return process.returncode, shown.decode(), errors.decode()


@pytest.mark.parametrize(
    ("number", "code"),
    [(signal.SIGHUP, 129), (signal.SIGINT, 130), (signal.SIGTERM, 143)],
    ids=["SIGHUP", "SIGINT", "SIGTERM"],
)
def test_a_run_signalled_at_a_prompt_stops_its_emulator(number: signal.Signals, code: int) -> None:
    returned, shown, errors = _at_the_prompt(lambda _, process: process.send_signal(number))

    assert returned == code, errors
    assert shown == "\r\nemulator stopped 1 time\r\n"
    assert errors.endswith(f"Interrupted by {number.name}\n")


def test_ctrl_c_at_a_prompt_needs_no_enter() -> None:
    returned, shown, errors = _at_the_prompt(lambda keyboard, _: os.write(keyboard, b"\x03"))

    assert returned == 130, errors
    assert shown.endswith("emulator stopped 1 time\r\n")


def test_ctrl_d_at_a_prompt_exits_2() -> None:
    returned, shown, errors = _at_the_prompt(lambda keyboard, _: os.write(keyboard, b"\x04"))

    assert returned == 2, errors
    assert shown.endswith("emulator stopped 1 time\r\n")
    assert errors.endswith("Error: no choice made: the input ended\n")
