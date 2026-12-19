# SPDX-License-Identifier: Apache-2.0
"""Domain events and the enums they carry."""

import dataclasses
from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
from enum import Enum

import pytest

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import BackCommand
from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource
from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.events import (
    AppRestarted,
    CommandExecuted,
    CrashDetected,
    CrashStreamGap,
    DomainEvent,
    EndReason,
    PhaseChanged,
    RestartReason,
    SessionEnded,
    SessionPhase,
    SessionStarted,
    SessionTimeout,
)
from bombarda.domain.identity import DeviceId, PackageName, SessionId
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig
from bombarda.domain.ui_stack import UiStack

SESSION = SessionId("session-1")
NOW = datetime(2026, 1, 1, tzinfo=UTC)
SECOND = timedelta(seconds=1)
MICROSECOND = timedelta(microseconds=1)
CONFIG = SessionConfig(IntensityProfile.LIGHT, NavigationMode.BLIND, 180 * SECOND, Seed(1))
DEVICE = DeviceInfo(
    DeviceId("emulator-5554"), DeviceKind.VIRTUAL, DeviceLink.LOCAL, "sdk", 34, False, ("x86_64",)
)
APP = AppMetadata(
    PackageName("com.example.app"),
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
CRASH = CrashEvent(
    id="crash-1",
    kind=CrashKind.ANR,
    package=APP.package,
    process="com.example.app",
    pid=1234,
    occurred_at=NOW,
    error_type="input_dispatching",
    source=CrashSource.LOG_STREAM,
    stack=None,
    raw_report="",
)

EXECUTED = ExecutedCommand(0, BackCommand(), NOW, NOW, CommandResult(CommandStatus.DONE))

NOT_UTC = [
    datetime(2026, 1, 1),  # naive
    datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=1))),
    datetime(2026, 1, 1, tzinfo=timezone(timedelta(microseconds=-1))),
]


@pytest.mark.parametrize(
    ("enum", "values"),
    [
        (RestartReason, ["after_crash", "after_hang", "left_app", "planned"]),
        (
            SessionPhase,
            ["bootstrap", "infiltrating", "exploring", "stressing", "recovering", "teardown"],
        ),
        (EndReason, ["timeout", "exhausted", "crash_loop", "interrupted", "error"]),
    ],
)
def test_the_enums_have_the_values_of_the_domain_model(enum: type[Enum], values: list[str]) -> None:
    assert [member.value for member in enum] == values


@pytest.mark.parametrize("at", [NOW, datetime(2026, 1, 1, tzinfo=timezone(timedelta()))])
def test_an_event_happens_at_a_utc_time(at: datetime) -> None:
    assert DomainEvent(SESSION, at).at == NOW


EVENTS_AT: list[Callable[[datetime], DomainEvent]] = [
    lambda at: DomainEvent(SESSION, at),
    lambda at: SessionStarted(SESSION, at, CONFIG, DEVICE, APP),
    lambda at: PhaseChanged(SESSION, at, None, SessionPhase.BOOTSTRAP),
    lambda at: CommandExecuted(SESSION, at, EXECUTED),
    lambda at: CrashDetected(SESSION, at, CRASH),
    lambda at: CrashStreamGap(SESSION, at, NOW, NOW, 0),
    lambda at: AppRestarted(SESSION, at, RestartReason.PLANNED, 1),
    lambda at: SessionTimeout(SESSION, at, SECOND),
    lambda at: SessionEnded(SESSION, at, EndReason.TIMEOUT, SECOND, SECOND, 2 * SECOND),
]


@pytest.mark.parametrize("make", EVENTS_AT)
@pytest.mark.parametrize("at", NOT_UTC)
def test_a_time_without_utc_is_refused(
    make: Callable[[datetime], DomainEvent], at: datetime
) -> None:
    with pytest.raises(InvariantViolation):
        make(at)


def test_an_event_is_immutable() -> None:
    event = DomainEvent(SESSION, NOW)

    with pytest.raises(dataclasses.FrozenInstanceError):
        event.at = NOW  # pyright: ignore[reportAttributeAccessIssue] - the point of the test


def test_a_started_session_carries_its_config_device_and_app() -> None:
    event = SessionStarted(SESSION, NOW, CONFIG, DEVICE, APP)

    assert (event.config, event.device, event.app) == (CONFIG, DEVICE, APP)


@pytest.mark.parametrize(
    ("previous", "current"),
    [(None, SessionPhase.BOOTSTRAP), (SessionPhase.STRESSING, SessionPhase.RECOVERING)],
)
def test_a_phase_change_names_both_states(
    previous: SessionPhase | None, current: SessionPhase
) -> None:
    event = PhaseChanged(SESSION, NOW, previous, current)

    assert (event.previous, event.current) == (previous, current)


def test_a_timeout_carries_the_active_time_spent() -> None:
    assert SessionTimeout(SESSION, NOW, 180 * SECOND).active_elapsed == 180 * SECOND


@pytest.mark.parametrize(
    ("setup", "active", "total"),
    [
        (timedelta(), timedelta(), timedelta()),
        (10 * SECOND, 180 * SECOND, 190 * SECOND),
        (10 * SECOND, 180 * SECOND, 190 * SECOND + MICROSECOND),
    ],
)
def test_a_session_lasts_at_least_its_setup_and_active_time(
    setup: timedelta, active: timedelta, total: timedelta
) -> None:
    event = SessionEnded(SESSION, NOW, EndReason.EXHAUSTED, setup, active, total)

    assert (event.setup_time, event.active_time, event.total_time) == (setup, active, total)


@pytest.mark.parametrize(
    ("setup", "active", "total"),
    [
        (10 * SECOND, 180 * SECOND, 190 * SECOND - MICROSECOND),
        (SECOND, timedelta(), timedelta()),
        (timedelta(), SECOND, timedelta()),
    ],
)
def test_a_total_time_shorter_than_its_parts_is_refused(
    setup: timedelta, active: timedelta, total: timedelta
) -> None:
    with pytest.raises(InvariantViolation):
        SessionEnded(SESSION, NOW, EndReason.ERROR, setup, active, total)


def test_an_executed_command_event_carries_the_entry_and_is_immutable() -> None:
    event = CommandExecuted(SESSION, NOW, EXECUTED)

    assert event.executed is EXECUTED
    assert event == CommandExecuted(SESSION, NOW, EXECUTED)
    with pytest.raises(dataclasses.FrozenInstanceError):
        event.executed = EXECUTED  # pyright: ignore[reportAttributeAccessIssue] - the point of the test


def test_a_detected_crash_carries_what_was_observed() -> None:
    assert CrashDetected(SESSION, NOW, CRASH).crash is CRASH


@pytest.mark.parametrize(
    ("end", "reconciled"),
    [(NOW, 0), (NOW + MICROSECOND, 1), (NOW + 5 * SECOND, 3)],
)
def test_a_gap_ends_at_or_after_its_start(end: datetime, reconciled: int) -> None:
    gap = CrashStreamGap(SESSION, end, NOW, end, reconciled)

    assert (gap.start, gap.end, gap.reconciled) == (NOW, end, reconciled)


@pytest.mark.parametrize(
    ("end", "reconciled"),
    [(NOW - MICROSECOND, 0), (NOW, -1)],
)
def test_a_gap_with_an_impossible_value_is_refused(end: datetime, reconciled: int) -> None:
    with pytest.raises(InvariantViolation):
        CrashStreamGap(SESSION, NOW, NOW, end, reconciled)


@pytest.mark.parametrize("bound", NOT_UTC)
def test_the_bounds_of_a_gap_are_utc_times(bound: datetime) -> None:
    with pytest.raises(InvariantViolation):
        CrashStreamGap(SESSION, NOW, bound, NOW, 0)
    with pytest.raises(InvariantViolation):
        CrashStreamGap(SESSION, NOW, NOW, bound, 0)


@pytest.mark.parametrize("attempt", [1, 3])
def test_a_restart_counts_its_attempts_from_one(attempt: int) -> None:
    event = AppRestarted(SESSION, NOW, RestartReason.AFTER_CRASH, attempt)

    assert (event.reason, event.attempt) == (RestartReason.AFTER_CRASH, attempt)


@pytest.mark.parametrize("attempt", [0, -1])
def test_a_restart_attempt_below_one_is_refused(attempt: int) -> None:
    with pytest.raises(InvariantViolation):
        AppRestarted(SESSION, NOW, RestartReason.LEFT_APP, attempt)
