# SPDX-License-Identifier: Apache-2.0
"""The event bus bound to the domain events."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import TypeVar

import pytest

from bombarda.application.event_bus import DomainEventBus
from bombarda.domain.events import (
    AppRestarted,
    DomainEvent,
    PhaseChanged,
    RestartReason,
    SessionPhase,
    SessionTimeout,
)
from bombarda.domain.identity import SessionId

T = TypeVar("T")

SESSION = SessionId("session-1")
NOW = datetime(2026, 1, 1, tzinfo=UTC)


def collect(into: list[T]) -> Callable[[T], Awaitable[None]]:
    async def handle(event: T) -> None:
        into.append(event)

    return handle


@pytest.mark.asyncio
async def test_subscribers_receive_domain_events_by_type_in_publish_order() -> None:
    every: list[DomainEvent] = []
    restarts: list[AppRestarted] = []
    events: list[DomainEvent] = [
        PhaseChanged(SESSION, NOW, None, SessionPhase.BOOTSTRAP),
        AppRestarted(SESSION, NOW, RestartReason.AFTER_CRASH, 1),
        SessionTimeout(SESSION, NOW, timedelta(minutes=3)),
    ]

    async with DomainEventBus() as bus:
        bus.subscribe(DomainEvent, collect(every))
        bus.subscribe(AppRestarted, collect(restarts))
        for event in events:
            bus.publish(event)

    assert every == events
    assert restarts == [events[1]]
