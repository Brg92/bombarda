# SPDX-License-Identifier: Apache-2.0
"""The bus of a session logs the traceback of a failing subscriber with the secrets masked."""

import logging

import pytest

from bombarda.application.session.bus import session_event_bus
from bombarda.domain.events import DomainEvent
from bombarda.domain.identity import SessionId
from bombarda.domain.secret import Placeholder, Secret
from tests.fakes.clock import ManualClock

pytestmark = pytest.mark.asyncio

SECRET = "hunter2-secret"


async def test_the_logged_traceback_holds_no_secret(caplog: pytest.LogCaptureFixture) -> None:
    bus = session_event_bus({Placeholder.PASSWORD: Secret(SECRET)})

    async def failing(event: DomainEvent) -> None:
        raise ValueError(f"the app said {SECRET}")

    bus.subscribe(DomainEvent, failing)
    with caplog.at_level(logging.ERROR):
        bus.publish(DomainEvent(SessionId("s"), ManualClock().utc_now()))
        await bus.aclose()

    text = caplog.text
    assert SECRET not in text
    assert "{{password}}" in text or Placeholder.PASSWORD.value in text
    assert "failing" in text
    assert "DomainEvent" in text
    assert "Traceback" in text


async def test_a_bus_with_no_secret_still_logs_the_failure(
    caplog: pytest.LogCaptureFixture,
) -> None:
    bus = session_event_bus({})

    async def failing(event: DomainEvent) -> None:
        raise ValueError("plain")

    bus.subscribe(DomainEvent, failing)
    with caplog.at_level(logging.ERROR):
        bus.publish(DomainEvent(SessionId("s"), ManualClock().utc_now()))
        await bus.aclose()

    assert "plain" in caplog.text
