# SPDX-License-Identifier: Apache-2.0
"""Fake platforms under the command line, so that no test of it reaches a device."""

from collections.abc import Awaitable, Callable
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any

import pytest

from bombarda.application.run_session import SessionResult
from bombarda.application.session.outcome import SessionOutcome
from bombarda.cli import commands, interactive
from bombarda.cli.compose import compose, compose_listing
from bombarda.cli.interactive import OverlongLine
from bombarda.domain.command_history import CommandRingBuffer
from bombarda.domain.events import EndReason, SessionEnded
from bombarda.domain.identity import SessionId
from bombarda.domain.ports import PlatformFactory
from bombarda.domain.session_config import SessionConfig
from bombarda.domain.session_context import SessionContext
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


def clean_outcome(**changes: Any) -> SessionOutcome:
    """The outcome of a session that ran to its time and found nothing."""
    outcome = SessionOutcome(
        reason=EndReason.TIMEOUT,
        setup_time=timedelta(seconds=10),
        active_time=timedelta(minutes=3),
        total_time=timedelta(minutes=4),
        executed_commands=12,
        has_findings=False,
        allowance_used_up=False,
    )
    return replace(outcome, **changes)


class ScriptedSessions:
    """Stands for `BlindSession`: each session ends at once with `outcome`.

    `made` holds what each one was built from, and `during` runs while it runs.
    """

    def __init__(self, outcome: SessionOutcome | None = None) -> None:
        self.outcome = clean_outcome() if outcome is None else outcome
        self.made: list[dict[str, Any]] = []
        self.during: Callable[[], Awaitable[None]] | None = None
        self.interrupts = 0

    def __call__(self, **kwargs: Any) -> "ScriptedSessions":
        self.made.append(kwargs)
        return self

    def interrupt(self) -> None:
        self.interrupts += 1

    async def run(self) -> SessionResult:
        if self.during is not None:
            await self.during()
        config: SessionConfig = self.made[-1]["config"]
        context = SessionContext(
            id=SessionId("session-1"),
            config=config,
            device=self.made[-1]["device"],
            secrets={},
            history=CommandRingBuffer.empty(config.history_size),
        )
        outcome = self.outcome
        ended = SessionEnded(
            context.id,
            datetime(2026, 1, 1, tzinfo=UTC),
            outcome.reason,
            outcome.setup_time,
            outcome.active_time,
            outcome.total_time,
        )
        return SessionResult(context, ended, outcome)


def use_sessions(
    monkeypatch: pytest.MonkeyPatch, outcome: SessionOutcome | None = None
) -> ScriptedSessions:
    """Make `run` end its sessions at once, without waiting on any clock."""
    sessions = ScriptedSessions(outcome)
    monkeypatch.setattr(commands, "BlindSession", sessions)
    return sessions


class ScriptedLines:
    """The lines a user types, one for each question; `None` ends the input."""

    def __init__(self, *lines: str | OverlongLine | None) -> None:
        self._lines = list(lines)

    async def read_line(self) -> str | OverlongLine | None:
        assert self._lines, "one question more than there are answers"
        return self._lines.pop(0)
