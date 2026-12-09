# SPDX-License-Identifier: Apache-2.0
"""Domain events and the enums they carry."""

import dataclasses
from datetime import UTC, datetime, timedelta, timezone
from enum import Enum

import pytest

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.events import DomainEvent, EndReason, RestartReason, SessionPhase
from bombarda.domain.identity import SessionId

SESSION = SessionId("session-1")
NOW = datetime(2026, 1, 1, tzinfo=UTC)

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


@pytest.mark.parametrize("at", NOT_UTC)
def test_a_time_without_utc_is_refused(at: datetime) -> None:
    with pytest.raises(InvariantViolation):
        DomainEvent(SESSION, at)


def test_an_event_is_immutable() -> None:
    event = DomainEvent(SESSION, NOW)

    with pytest.raises(dataclasses.FrozenInstanceError):
        event.at = NOW  # pyright: ignore[reportAttributeAccessIssue]
