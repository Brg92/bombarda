# SPDX-License-Identifier: Apache-2.0
"""The interactive choice of the device and the app in a terminal (ADR-0043)."""

import asyncio
import codecs
import contextlib
import enum
import os
import sys
from collections.abc import Callable, Sequence
from typing import Protocol, TextIO

import typer

from bombarda.application.target_selection import SelectionFailed
from bombarda.cli.render import app_rows, device_heading, plural
from bombarda.domain.device import DeviceInfo
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.text import one_line

_READ_SIZE = 4096  # bytes, a whole line of a terminal
# Package names are at most 255 characters and the indices are a few digits.
MAX_LINE = 4096


def _is_terminal(stream: TextIO | None) -> bool:
    """Whether a standard stream is a terminal; it may be missing or closed."""
    try:
        return stream is not None and stream.isatty()
    except ValueError:  # closed
        return False


def is_interactive(*, ci: bool) -> bool:
    """Whether the user can be asked: only `--ci` and the two terminals decide (ADR-0043)."""
    return not ci and _is_terminal(sys.stdin) and _is_terminal(sys.stdout)


class OverlongLine(enum.Enum):
    """What a reader returns for a line longer than `MAX_LINE`: nothing of it is kept."""

    MARKER = "overlong"


OVERLONG = OverlongLine.MARKER


class LineReader:
    """Reads the lines typed at a terminal without blocking the event loop (ADR-0043 d).

    A stop signal cancels the wait at once, which `input` would not let it do. What follows a
    line is kept for the next one. The settings of the terminal are not changed.

    A line holds at most `MAX_LINE` characters: past that the reader forgets what it has and
    keeps discarding up to the next line break, then returns `OVERLONG` for that line, so that
    memory stays bounded and nothing is silently cut into an answer that looks valid.
    """

    def __init__(self, descriptor: int) -> None:
        self._descriptor = descriptor
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._pending = ""
        self._discarding = False

    async def read_line(self) -> str | OverlongLine | None:
        """The next line without its end, `OVERLONG`, or `None` at the end of the input."""
        while True:
            line, newline, rest = self._pending.partition("\n")
            if newline:
                self._pending = rest
                too_long = self._discarding or len(line) > MAX_LINE
                self._discarding = False
                return OVERLONG if too_long else line
            if len(self._pending) > MAX_LINE:
                self._discarding = True
                self._pending = ""
            await _readable(self._descriptor)
            try:
                typed = os.read(self._descriptor, _READ_SIZE)
            except BlockingIOError:
                continue
            except OSError:  # a terminal that is gone
                typed = b""
            if not typed:
                self._decoder.reset()
                self._pending = ""
                self._discarding = False
                return None
            self._pending += self._decoder.decode(typed)


async def _readable(descriptor: int) -> None:
    """Wait until `descriptor` has something to read, or has reached its end."""
    loop = asyncio.get_running_loop()
    ready: asyncio.Future[None] = loop.create_future()

    def wake() -> None:
        if not ready.done():
            ready.set_result(None)

    loop.add_reader(descriptor, wake)
    try:
        await ready
    finally:
        loop.remove_reader(descriptor)


class Lines(Protocol):
    """Where the answers of the user come from."""

    async def read_line(self) -> str | OverlongLine | None:
        """The next line without its end, `OVERLONG` for one too long to keep, or `None`."""
        ...


def terminal_lines() -> Lines:
    return LineReader(sys.stdin.fileno())


class TerminalChooser:
    """Asks for the device and the app with numbered lines on standard output (ADR-0043 e).

    `open_lines` is called at the first question, so that a run that asks nothing reads nothing.
    """

    def __init__(self, open_lines: Callable[[], Lines]) -> None:
        self._open_lines = open_lines
        self._lines: Lines | None = None
        self.chose_device = False

    async def choose_device(self, devices: Sequence[DeviceInfo]) -> DeviceId:
        for number, device in enumerate(devices, start=1):
            typer.echo(f"{number}) {device_heading(device)}")
        typer.echo(
            "Not listed? `bombarda list` and `bombarda doctor` say why a device is not ready."
        )
        while True:
            answer = await self._ask(f"Device [1-{len(devices)}]: ")
            number = _number_up_to(answer, len(devices))
            if number is not None:
                self.chose_device = True
                return devices[number - 1].id
            typer.echo(f"Type a number from 1 to {len(devices)}.")

    async def choose_app(self, device: DeviceId, apps: Sequence[InstalledApp]) -> PackageName:
        count = len(apps)
        digits = len(str(count))
        rows = [f"{number:>{digits}}) {row}" for number, row in enumerate(app_rows(apps), start=1)]
        typer.echo(
            f"{plural(count, 'third-party app')} on {one_line(device.value)}: "
            "type part of a package name to filter."
        )
        typer.echo("\n".join(rows))
        while True:
            answer = await self._ask(f"App [1-{count}]: ")
            if not answer or (answer.isascii() and answer.isdigit()):
                number = _number_up_to(answer, count)
                if number is not None:
                    return apps[number - 1].package
                typer.echo(f"Type a number from 1 to {count}, or part of a package name.")
                continue
            found = _matching(apps, answer)
            if len(found) == 1:
                return apps[found[0]].package
            if found:
                typer.echo("\n".join(rows[index] for index in found))
            else:
                typer.echo(one_line(f"No package name contains {answer!r}."))

    async def _ask(self, prompt: str) -> str:
        if self._lines is None:
            self._lines = self._open_lines()
        while True:
            typer.echo(prompt, nl=False)
            try:
                line = await self._lines.read_line()
            except asyncio.CancelledError:
                _end_the_line()
                raise
            if line is None:
                _end_the_line()
                raise SelectionFailed("no choice made: the input ended")
            if line is not OVERLONG:
                return line.strip()
            # An answer cut short could name another package: it is refused, not shortened.
            typer.echo(f"That line is longer than {MAX_LINE} characters: type it again.")


def _end_the_line() -> None:
    """Leave the line of a prompt that got no answer; the terminal may be gone."""
    with contextlib.suppress(OSError):
        typer.echo()


def _number_up_to(answer: str, highest: int) -> int | None:
    """The number from 1 to `highest` that `answer` is, if it is one."""
    if not (answer.isascii() and answer.isdigit()):
        return None
    number = int(answer)
    return number if 1 <= number <= highest else None


def _matching(apps: Sequence[InstalledApp], text: str) -> list[int]:
    """Where the apps that `text` names are: the exact package, or all that contain it."""
    for index, app in enumerate(apps):
        if app.package.value == text:
            return [index]
    wanted = text.casefold()
    return [index for index, app in enumerate(apps) if wanted in app.package.value.casefold()]
