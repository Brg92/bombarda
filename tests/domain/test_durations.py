# SPDX-License-Identifier: Apache-2.0
"""No duration of the domain is negative (ADR-0030)."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest

from bombarda.domain.command_history import CommandRingBuffer
from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.events import EndReason, SessionEnded, SessionTimeout
from bombarda.domain.identity import DeviceId, SessionId
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig
from bombarda.domain.session_context import SessionContext

SESSION = SessionId("session-1")
NOW = datetime(2026, 1, 1, tzinfo=UTC)
ZERO = timedelta()
SECOND = timedelta(seconds=1)
MICROSECOND = timedelta(microseconds=1)
CONFIG = SessionConfig(IntensityProfile.LIGHT, NavigationMode.BLIND, 180 * SECOND, Seed(1))
DEVICE = DeviceInfo(
    DeviceId("emulator-5554"), DeviceKind.VIRTUAL, DeviceLink.LOCAL, "sdk", 34, False, ("x86_64",)
)

# One builder per duration field. The other values keep every other invariant satisfied, so only
# the sign of the field under test decides the outcome.
DURATION_FIELDS: dict[str, Callable[[timedelta], object]] = {
    "SessionTimeout.active_elapsed": lambda value: SessionTimeout(SESSION, NOW, value),
    "SessionEnded.setup_time": lambda value: SessionEnded(
        SESSION, NOW, EndReason.ERROR, value, ZERO, max(value, ZERO)
    ),
    "SessionEnded.active_time": lambda value: SessionEnded(
        SESSION, NOW, EndReason.ERROR, ZERO, value, max(value, ZERO)
    ),
    "SessionEnded.total_time": lambda value: SessionEnded(
        SESSION, NOW, EndReason.ERROR, ZERO, ZERO, value
    ),
    "SessionContext.active_elapsed": lambda value: SessionContext(
        SESSION,
        CONFIG,
        DEVICE,
        {},
        CommandRingBuffer.empty(CONFIG.history_size),
        active_elapsed=value,
    ),
}


@pytest.mark.parametrize("make", DURATION_FIELDS.values(), ids=DURATION_FIELDS.keys())
def test_a_duration_is_never_negative(make: Callable[[timedelta], object]) -> None:
    with pytest.raises(InvariantViolation, match="a duration cannot be negative"):
        make(-MICROSECOND)

    make(ZERO)
    make(SECOND)
