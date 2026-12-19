# SPDX-License-Identifier: Apache-2.0
"""ExecutedCommand and CommandRingBuffer (ADR-0049)."""

import dataclasses
from datetime import UTC, datetime, timedelta, timezone

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.command_history import CommandRingBuffer, ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import BackCommand, InputTextCommand
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.secret import Placeholder, TextTemplate
from tests.domain.command_strategies import ANY_COMMAND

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


# --- CommandRingBuffer

INSTANTS = st.datetimes(
    min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1), timezones=st.just(UTC)
)
RESULTS = st.builds(CommandResult, st.sampled_from(CommandStatus), st.none() | st.text())


@st.composite
def histories(draw: st.DrawFn) -> list[ExecutedCommand]:
    """Executed commands with increasing sequences, gaps allowed, times in any order."""
    steps = draw(st.lists(st.integers(1, 3), max_size=20))
    first = draw(st.integers(0, 5))
    entries: list[ExecutedCommand] = []
    sequence = first
    for step in steps:
        started_at = draw(INSTANTS)
        duration = draw(st.timedeltas(timedelta(), timedelta(seconds=10)))
        entries.append(
            ExecutedCommand(
                sequence, draw(ANY_COMMAND), started_at, started_at + duration, draw(RESULTS)
            )
        )
        sequence += step
    return entries


def fill(capacity: int, entries: list[ExecutedCommand]) -> CommandRingBuffer:
    buffer = CommandRingBuffer.empty(capacity)
    for entry in entries:
        buffer = buffer.append(entry)
    return buffer


@given(capacity=st.integers(1, 8), appended=histories())
def test_it_keeps_the_last_commands_in_order_and_counts_the_others(
    capacity: int, appended: list[ExecutedCommand]
) -> None:
    buffer = fill(capacity, appended)

    assert buffer.capacity == capacity
    assert len(buffer.entries) == min(capacity, len(appended))
    assert buffer.dropped == max(0, len(appended) - capacity)
    assert buffer.dropped + len(buffer.entries) == len(appended)
    assert list(buffer.entries) == appended[len(appended) - len(buffer.entries) :]
    assert buffer.truncated == (len(appended) > capacity)


@given(capacity=st.integers(1, 8), appended=histories(), instant=INSTANTS)
def test_until_keeps_the_commands_started_at_or_before_an_instant(
    capacity: int, appended: list[ExecutedCommand], instant: datetime
) -> None:
    buffer = fill(capacity, appended)

    expected = tuple(entry for entry in buffer.entries if entry.started_at <= instant)
    assert buffer.until(instant) == expected


@given(capacity=st.integers(1, 8), appended=histories().filter(bool))
def test_until_after_every_command_is_all_of_them_and_before_every_one_is_none(
    capacity: int, appended: list[ExecutedCommand]
) -> None:
    buffer = fill(capacity, appended)
    starts = [entry.started_at for entry in buffer.entries]

    assert buffer.until(max(starts)) == buffer.entries
    assert buffer.until(min(starts) - MICROSECOND) == ()


@given(capacity=st.integers(1, 8), appended=histories().filter(bool))
def test_append_never_changes_the_original(capacity: int, appended: list[ExecutedCommand]) -> None:
    before = fill(capacity, appended[:-1])
    copy = dataclasses.replace(before)

    after = before.append(appended[-1])

    assert before == copy
    assert after.entries[-1] == appended[-1]


@given(appended=histories().filter(bool))
def test_capacity_one_keeps_only_the_last_command(appended: list[ExecutedCommand]) -> None:
    buffer = fill(1, appended)

    assert buffer.entries == (appended[-1],)
    assert buffer.dropped == len(appended) - 1


def test_a_new_history_is_empty_and_complete() -> None:
    buffer = CommandRingBuffer.empty(100)

    assert (buffer.capacity, buffer.entries, buffer.dropped) == (100, (), 0)
    assert not buffer.truncated
    assert buffer.until(NOW) == ()


def test_a_history_is_immutable() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        CommandRingBuffer.empty(1).dropped = 1  # type: ignore[misc]


@pytest.mark.parametrize("sequence", [4, 5], ids=["lower", "equal"])
def test_append_rejects_a_sequence_that_does_not_increase(sequence: int) -> None:
    buffer = CommandRingBuffer.empty(3).append(executed(5))

    with pytest.raises(InvariantViolation, match="sequence increases"):
        buffer.append(executed(sequence))


def test_append_rejects_a_sequence_that_does_not_increase_after_a_drop() -> None:
    buffer = CommandRingBuffer.empty(1).append(executed(1)).append(executed(2))
    assert buffer.truncated

    with pytest.raises(InvariantViolation, match="sequence increases"):
        buffer.append(executed(2))


def test_gaps_in_the_sequence_and_times_out_of_order_are_allowed() -> None:
    later, earlier = executed(1, NOW + SECOND), executed(7, NOW)

    buffer = CommandRingBuffer.empty(2).append(later).append(earlier)

    assert buffer.entries == (later, earlier)
    assert buffer.until(NOW) == (earlier,)


def test_a_failed_command_stays_in_the_history() -> None:
    failed = ExecutedCommand(
        1, BackCommand(), NOW, NOW, CommandResult(CommandStatus.FAILED, "timeout")
    )

    buffer = CommandRingBuffer.empty(2).append(executed(0)).append(failed)

    assert buffer.entries == (executed(0), failed)


@pytest.mark.parametrize(
    ("capacity", "entries", "dropped", "message"),
    [
        (0, (), 0, "at least 1 command"),
        (1, (executed(0), executed(1)), 0, "cannot hold 2 commands"),
        (2, (executed(1), executed(1)), 0, "sequence increases"),
        (2, (executed(2), executed(1)), 0, "sequence increases"),
        (1, (executed(0),), -1, "cannot be negative"),
        (1, (), 1, "keeps the latest one"),
    ],
    ids=["no capacity", "over capacity", "repeated", "decreasing", "negative drop", "empty drop"],
)
def test_an_invalid_history_cannot_be_built(
    capacity: int, entries: tuple[ExecutedCommand, ...], dropped: int, message: str
) -> None:
    with pytest.raises(InvariantViolation, match=message):
        CommandRingBuffer(capacity, entries, dropped)


@pytest.mark.parametrize(
    "instant",
    [datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=-5)))],
    ids=["naive", "not UTC"],
)
def test_until_rejects_an_instant_that_is_not_utc(instant: datetime) -> None:
    with pytest.raises(InvariantViolation, match="in UTC"):
        CommandRingBuffer.empty(1).until(instant)
