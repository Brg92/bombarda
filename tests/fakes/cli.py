# SPDX-License-Identifier: Apache-2.0
"""Fake platforms under the command line, so that no test of it reaches a device."""

from collections.abc import Callable
from functools import partial

import pytest

from bombarda.cli import commands, interactive
from bombarda.cli.compose import compose, compose_listing
from bombarda.cli.interactive import OverlongLine
from bombarda.domain.ports import PlatformFactory
from bombarda.infrastructure.platforms import PlatformSettings


def use_platform(
    monkeypatch: pytest.MonkeyPatch, make_factory: Callable[[PlatformSettings], PlatformFactory]
) -> None:
    """Make the commands assemble from `make_factory` instead of the Android platform."""
    platforms = {"android": make_factory}
    monkeypatch.setattr(commands, "compose", partial(compose, platforms=platforms))
    monkeypatch.setattr(commands, "compose_listing", partial(compose_listing, platforms))


def use_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the commands see a terminal, which the test runner is not."""

    def is_terminal(stream: object) -> bool:
        return True

    monkeypatch.setattr(interactive, "_is_terminal", is_terminal)


class ScriptedLines:
    """The lines a user types, one for each question; `None` ends the input."""

    def __init__(self, *lines: str | OverlongLine | None) -> None:
        self._lines = list(lines)

    async def read_line(self) -> str | OverlongLine | None:
        assert self._lines, "one question more than there are answers"
        return self._lines.pop(0)
