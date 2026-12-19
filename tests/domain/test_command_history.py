# SPDX-License-Identifier: Apache-2.0
"""ExecutedCommand and CommandRingBuffer (ADR-0049)."""

import dataclasses
from datetime import UTC, datetime, timedelta, timezone

import pytest

from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import BackCommand, InputTextCommand
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.secret import Placeholder, TextTemplate

NOW = datetime(2026, 1, 1, tzinfo=UTC)
SECOND = timedelta(seconds=1)
MICROSECOND = timedelta(microseconds=1)
DONE = CommandResult(CommandStatus.DONE)


def executed(sequence: int, started_at: datetime = NOW) -> ExecutedCommand:
    return ExecutedCommand(sequence, BackCommand(), started_at, started_at + SECOND, DONE)


# --- ExecutedCommand


def test_an_executed_command_holds_what_ran_and_how_it_went() -> None:
    entry = ExecutedCommand(0, BackCommand(), NOW, NOW, DONE)

    assert (entry.sequence, entry.command, entry.result) == (0, BackCommand(), DONE)
    assert entry.started_at == entry.finished_at == NOW


def test_an_executed_command_is_immutable() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        executed(0).sequence = 1  # type: ignore[misc]


def test_a_sequence_cannot_be_negative() -> None:
    with pytest.raises(InvariantViolation, match="sequence cannot be negative"):
        executed(-1)


@pytest.mark.parametrize(
    "instant",
    [datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=1)))],
    ids=["naive", "not UTC"],
)
@pytest.mark.parametrize("field", ["started_at", "finished_at"])
def test_its_times_are_in_utc(field: str, instant: datetime) -> None:
    with pytest.raises(InvariantViolation, match="in UTC"):
        dataclasses.replace(executed(0, NOW - SECOND), **{field: instant})


def test_a_command_cannot_finish_before_it_starts() -> None:
    with pytest.raises(InvariantViolation, match="cannot finish before it starts"):
        ExecutedCommand(0, BackCommand(), NOW, NOW - MICROSECOND, DONE)


def test_a_failed_command_is_an_executed_command_too() -> None:
    failed = CommandResult(CommandStatus.FAILED, "no focused field")

    entry = ExecutedCommand(3, BackCommand(), NOW, NOW + SECOND, failed)

    assert entry.result == failed


def test_text_input_holds_placeholders_and_never_a_secret_value() -> None:
    command = InputTextCommand(TextTemplate(("user: ", Placeholder.PASSWORD)))

    entry = ExecutedCommand(0, command, NOW, NOW, DONE)

    assert entry.command == command
    assert Placeholder.PASSWORD in command.text.parts
