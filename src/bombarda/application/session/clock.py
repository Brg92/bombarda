# SPDX-License-Identifier: Apache-2.0
"""The clock of a session: time, and a sleep that goes with it (ADR-0056).

A session reads the monotonic clock for every duration and the UTC clock for the instants it
stamps on commands and events. Every wait of the session ends by `sleep`, so a test that
provides its own clock moves time by hand and never waits.
"""

import asyncio
import time
from datetime import UTC, datetime
from typing import Protocol


class Clock(Protocol):
    def monotonic(self) -> float:
        """Seconds on a clock that never goes back."""
        ...

    def utc_now(self) -> datetime:
        """The host time, aware and in UTC."""
        ...

    async def sleep(self, seconds: float) -> None:
        """Wait on this clock."""
        ...


class SystemClock:
    """The clock of the host."""

    def monotonic(self) -> float:
        return time.monotonic()

    def utc_now(self) -> datetime:
        return datetime.now(UTC)

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)
