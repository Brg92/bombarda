# SPDX-License-Identifier: Apache-2.0
"""The summary at the end of a run (ADR-0057)."""

from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

import pytest

from bombarda.cli.render import render_run_summary
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.command_history import CommandRingBuffer, ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import BackCommand
from bombarda.domain.crash_group import CrashGroup
from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.events import CrashStreamGap, EndReason, SessionEnded
from bombarda.domain.identity import DeviceId, PackageName, SessionId
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig
from bombarda.domain.session_context import SessionContext
from bombarda.domain.ui_stack import UiStack

T0 = datetime(2026, 12, 8, 17, 38, 35, tzinfo=UTC)
TARGET = "com.example.app"
CONFIG = SessionConfig(
    IntensityProfile.LIGHT, NavigationMode.BLIND, timedelta(minutes=3), Seed(1234567890)
)
DEVICE = DeviceInfo(
    DeviceId("emulator-5554"), DeviceKind.VIRTUAL, DeviceLink.LOCAL, "sdk", 34, False, ("x86_64",)
)
APP = AppMetadata(
    PackageName(TARGET),
    "1.0",
    1,
    34,
    True,
    (),
    (),
    frozenset({UiStack.VIEWS}),
    (),
    ("com.example",),
)


def context(
    history: CommandRingBuffer | None = None, app: AppMetadata | None = APP
) -> SessionContext:
    return SessionContext(
        id=SessionId("session-1"),
        config=CONFIG,
        device=DEVICE,
        secrets={},
        history=history or CommandRingBuffer.empty(CONFIG.history_size),
        app=app,
    )


def ended(
    reason: EndReason = EndReason.TIMEOUT,
    *,
    setup: timedelta = timedelta(seconds=42),
    active: timedelta = timedelta(minutes=3),
    total: timedelta | None = None,
) -> SessionEnded:
    return SessionEnded(SessionId("session-1"), T0, reason, setup, active, total or setup + active)


def summary(
    *,
    reason: EndReason = EndReason.TIMEOUT,
    groups: Sequence[CrashGroup] = (),
    gaps: Sequence[CrashStreamGap] = (),
    ctx: SessionContext | None = None,
    **durations: timedelta,
) -> list[str]:
    text = render_run_summary(
        ctx or context(), ended(reason, **durations), groups=groups, gaps=gaps
    )
    return text.split("\n")


def command(sequence: int) -> ExecutedCommand:
    return ExecutedCommand(
        sequence,
        BackCommand(),
        T0 + timedelta(seconds=sequence),
        T0 + timedelta(seconds=sequence, milliseconds=100),
        CommandResult(CommandStatus.DONE),
    )


class TestEndReason:
    @pytest.mark.parametrize(
        ("reason", "words"),
        [
            (EndReason.TIMEOUT, "active time used up"),
            (EndReason.EXHAUSTED, "nothing left to try"),
            (EndReason.CRASH_LOOP, "the app can no longer be restarted"),
            (EndReason.INTERRUPTED, "interrupted"),
            (EndReason.ERROR, "stopped by an error"),
        ],
    )
    def test_each_reason_is_said_in_words(self, reason: EndReason, words: str) -> None:
        assert summary(reason=reason)[0] == f"Session ended: {words}"


class TestTime:
    def test_the_three_durations_are_shown(self) -> None:
        assert summary()[1] == "Time: active 3 min 00 s, setup 42 s, total 3 min 42 s"

    def test_a_zero_duration_is_zero_seconds(self) -> None:
        zero = timedelta()
        line = summary(setup=zero, active=zero)[1]
        assert line == "Time: active 0 s, setup 0 s, total 0 s"

    def test_hours_are_shown_with_padded_minutes_and_seconds(self) -> None:
        line = summary(setup=timedelta(seconds=5), active=timedelta(hours=1, minutes=2, seconds=5))[
            1
        ]
        assert line == "Time: active 1 h 02 min 05 s, setup 5 s, total 1 h 02 min 10 s"

    def test_exact_hours_keep_their_zeros(self) -> None:
        line = summary(setup=timedelta(), active=timedelta(hours=2))[1]
        assert line == "Time: active 2 h 00 min 00 s, setup 0 s, total 2 h 00 min 00 s"

    def test_a_longer_total_than_the_sum_is_shown_as_given(self) -> None:
        line = summary(total=timedelta(minutes=5))[1]
        assert line.endswith("total 5 min 00 s")

    def test_fractions_of_a_second_are_rounded_down(self) -> None:
        line = summary(
            setup=timedelta(milliseconds=400),
            active=timedelta(seconds=59, milliseconds=500),
            total=timedelta(seconds=60, milliseconds=200),
        )[1]
        assert line == "Time: active 59 s, setup 0 s, total 1 min 00 s"


class TestCommands:
    def test_none_executed(self) -> None:
        assert summary()[2] == "Commands: 0"

    def test_the_commands_in_the_history_are_counted(self) -> None:
        history = CommandRingBuffer.empty(CONFIG.history_size).append(command(0)).append(command(5))
        assert summary(ctx=context(history))[2] == "Commands: 2"

    def test_the_commands_a_full_history_dropped_are_counted_too(self) -> None:
        history = CommandRingBuffer.empty(CONFIG.history_size)
        for sequence in range(CONFIG.history_size + 7):
            history = history.append(command(sequence * 3))
        assert history.dropped == 7
        assert summary(ctx=context(history))[2] == f"Commands: {CONFIG.history_size + 7}"
