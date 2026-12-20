# SPDX-License-Identifier: Apache-2.0
"""The clocks of a session: setup, active and total time (state machine §6, ADR-0010, ADR-0024)."""

from dataclasses import dataclass
from datetime import timedelta
from enum import Enum

from bombarda.application.session.clock import Clock


class Bucket(Enum):
    """Where the time of a state goes."""

    SETUP = "setup"  # BOOTSTRAP, and any recovery before the first stable screen
    ACTIVE = "active"  # STRESSING
    RECOVERY = "recovery"  # RECOVERING after the first stable screen: free up to the allowance
    FINAL = "final"  # the final cold start: total time only
    TEARDOWN = "teardown"


@dataclass(frozen=True)
class Durations:
    setup: timedelta
    active: timedelta
    total: timedelta


class SessionTimer:
    """Adds up the time spent in each kind of state from a monotonic clock.

    Active time is the time of `STRESSING` plus the time of recovery beyond the allowance. The
    total time covers everything, so it is never shorter than setup plus active.
    """

    def __init__(self, clock: Clock, budget: timedelta, allowance: timedelta) -> None:
        self._clock = clock
        self._budget = budget.total_seconds()
        self._allowance = allowance.total_seconds()
        self._began = clock.monotonic()
        self._since = self._began
        self._bucket = Bucket.SETUP
        self._spent = dict.fromkeys(Bucket, 0.0)
        self._stable = False
        # Where setup ends: the first stable screen, or teardown when there was none.
        self._setup_end: float | None = None

    @property
    def stable_reached(self) -> bool:
        return self._stable

    def enter(self, bucket: Bucket) -> None:
        """Close the bucket that runs and start `bucket`.

        A recovery before the first stable screen is setup.
        """
        now = self._clock.monotonic()
        self._spent[self._bucket] += max(0.0, now - self._since)
        self._since = now
        if bucket is Bucket.RECOVERY and not self._stable:
            bucket = Bucket.SETUP
        if bucket is Bucket.TEARDOWN and self._setup_end is None:
            self._setup_end = now
        self._bucket = bucket

    def mark_stable(self) -> None:
        """Fix the setup time at the first stable screen; later calls change nothing."""
        if not self._stable:
            self._stable = True
            self._setup_end = self._clock.monotonic()

    def _spent_now(self, bucket: Bucket) -> float:
        running = max(0.0, self._clock.monotonic() - self._since) if self._bucket is bucket else 0.0
        return self._spent[bucket] + running

    def active_elapsed(self) -> timedelta:
        excess = max(0.0, self._spent_now(Bucket.RECOVERY) - self._allowance)
        return timedelta(seconds=self._spent_now(Bucket.ACTIVE) + excess)

    def budget_reached(self) -> bool:
        return self.active_elapsed().total_seconds() >= self._budget

    def allowance_used_up(self) -> bool:
        return self._spent_now(Bucket.RECOVERY) >= self._allowance

    def durations(self) -> Durations:
        now = self._clock.monotonic()
        end = self._setup_end if self._setup_end is not None else now
        setup = timedelta(seconds=max(0.0, end - self._began))
        active = self.active_elapsed()
        total = timedelta(seconds=max(0.0, now - self._began))
        return Durations(setup, active, max(total, setup + active))
