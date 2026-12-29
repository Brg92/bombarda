# SPDX-License-Identifier: Apache-2.0
"""Which command a crash is blamed on, and from where the commands are sent again (ADR-0062)."""

from datetime import UTC, datetime, timedelta

from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import (
    ActionCommand,
    LaunchAppCommand,
    SendIntentCommand,
    StopAppCommand,
)
from bombarda.domain.crash_attribution import Attribution, attribute
from bombarda.domain.intent import IntentSpec
from bombarda.domain.stack_trace import StackFrame, StackTrace
from tests.fakes.dummy_app import LABEL, PROFILE, SYNC_SERVICE

START = datetime(2026, 12, 29, 10, 0, tzinfo=UTC)
LAUNCH = LaunchAppCommand()
STOP = StopAppCommand()
TO_PROFILE = SendIntentCommand(IntentSpec(component=PROFILE))
TO_LABEL = SendIntentCommand(IntentSpec(component=LABEL))
TO_SERVICE = SendIntentCommand(IntentSpec(component=SYNC_SERVICE))


def history(*entries: tuple[float, ActionCommand]) -> list[ExecutedCommand]:
    """Commands by the second each started at, numbered from 0."""
    return [
        ExecutedCommand(
            number,
            command,
            START + timedelta(seconds=at),
            START + timedelta(seconds=at),
            CommandResult(CommandStatus.DONE),
        )
        for number, (at, command) in enumerate(entries)
    ]


def trace(*owners: str, cause: StackTrace | None = None) -> StackTrace:
    frames = tuple(StackFrame(owner, "run") for owner in owners)
    return StackTrace("java.lang.Error", None, frames, cause)


def blame(
    entries: list[ExecutedCommand],
    stack: StackTrace | None,
    at: float,
    refused: frozenset[int] = frozenset(),
) -> Attribution:
    return attribute(
        entries,
        stack,
        START + timedelta(seconds=at),
        settle_window=timedelta(seconds=5),
        interval=timedelta(seconds=1),
        refused=refused,
    )


def sequence_of(found: Attribution) -> int | None:
    return None if found.blamed is None else found.blamed.sequence


TWO = history((0, LAUNCH), (6, TO_PROFILE), (6.1, TO_LABEL), (7.2, TO_PROFILE), (7.3, TO_LABEL))


def test_the_most_recent_intent_whose_component_the_stack_names_is_blamed() -> None:
    found = blame(TWO, trace("android.os.Looper", PROFILE.class_name), 7.5)

    assert sequence_of(found) == 3
    assert (found.resume_after, found.paced) == (3, False)


def test_a_frame_of_a_cause_matches() -> None:
    stack = trace("android.app.ActivityThread", cause=trace(LABEL.class_name))

    assert sequence_of(blame(TWO, stack, 7.5)) == 4


def test_a_frame_of_an_inner_class_matches_and_a_longer_name_does_not() -> None:
    assert sequence_of(blame(TWO, trace(f"{PROFILE.class_name}$1"), 7.5)) == 3

    # `ProfileActivityHelper` is another class: the time decides.
    found = blame(TWO, trace(f"{PROFILE.class_name}Helper"), 7.5)
    assert sequence_of(found) == 4


def test_an_intent_older_than_the_settle_window_does_not_match() -> None:
    entries = history((0, LAUNCH), (6, TO_PROFILE), (12, TO_LABEL))

    # The profile is named, but its Intent is too old: the time decides.
    assert sequence_of(blame(entries, trace(PROFILE.class_name), 12.1)) == 2


def test_only_the_intents_of_the_latest_launch_are_matched() -> None:
    entries = history((0, LAUNCH), (6, TO_PROFILE), (6.2, STOP), (6.3, LAUNCH), (6.4, TO_LABEL))

    found = blame(entries, trace(PROFILE.class_name), 6.5)

    assert sequence_of(found) == 4


def test_a_refused_intent_caused_nothing() -> None:
    entries = history((0, LAUNCH), (6, TO_SERVICE), (7.5, TO_PROFILE), (7.6, TO_SERVICE))

    found = blame(entries, trace(SYNC_SERVICE.class_name), 7.7, refused=frozenset({3}))

    assert sequence_of(found) == 1


def test_a_refused_intent_is_not_blamed_by_time_either() -> None:
    entries = history((0, LAUNCH), (6, TO_PROFILE), (6.5, TO_SERVICE))

    assert sequence_of(blame(entries, None, 6.6, refused=frozenset({2}))) == 1


def test_without_a_match_the_time_blames_and_the_interval_is_searched() -> None:
    entries = history((0, LAUNCH), (6, TO_PROFILE), (7, TO_LABEL), (7.5, TO_PROFILE))
    native = trace("/data/app/lib/x86_64/libdummy.so")

    for stack in (None, trace(), native):
        found = blame(entries, stack, 7.8)
        # Blamed on the last one; sent again from after the earliest of the last second.
        assert (sequence_of(found), found.resume_after, found.paced) == (3, 2, True)


def test_without_an_intent_in_the_interval_the_pass_resumes_after_the_blamed_one() -> None:
    entries = history((0, LAUNCH), (6, TO_PROFILE))

    found = blame(entries, None, 9)

    assert (sequence_of(found), found.resume_after, found.paced) == (1, 1, False)


def test_a_force_stop_is_never_blamed() -> None:
    entries = history((0, LAUNCH), (6, TO_PROFILE), (6.2, STOP))

    assert sequence_of(blame(entries, None, 6.3)) == 1
    assert sequence_of(blame(entries, trace(PROFILE.class_name), 6.3)) == 1


def test_a_crash_before_any_intent_is_the_launch() -> None:
    entries = history((0, LAUNCH))

    found = blame(entries, trace(PROFILE.class_name), 1)

    assert (sequence_of(found), found.paced) == (0, False)


def test_a_crash_before_any_command_blames_none() -> None:
    assert blame([], None, 1) == Attribution(None, None, paced=False)


def test_an_implicit_intent_has_no_component_to_match() -> None:
    entries = history((0, LAUNCH), (6, SendIntentCommand(IntentSpec(action="a.b.VIEW"))))

    assert blame(entries, trace("a.b.Viewer"), 6.1).paced
