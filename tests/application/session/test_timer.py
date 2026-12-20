# SPDX-License-Identifier: Apache-2.0
"""The setup, active and total clocks of a session (state machine §6)."""

from datetime import timedelta

import pytest

from bombarda.application.session.parameters import SessionParameters
from bombarda.application.session.timer import Bucket, SessionTimer
from bombarda.domain.errors import InvariantViolation
from tests.fakes.clock import ManualClock

BUDGET = timedelta(seconds=100)
ALLOWANCE = timedelta(seconds=30)


async def make() -> tuple[ManualClock, SessionTimer]:
    clock = ManualClock()
    return clock, SessionTimer(clock, BUDGET, ALLOWANCE)


@pytest.mark.asyncio
async def test_setup_runs_to_the_first_stable_screen_and_active_time_starts_there() -> None:
    clock, timer = await make()
    await clock.advance(7)
    timer.mark_stable()
    timer.enter(Bucket.ACTIVE)
    await clock.advance(20)

    durations = timer.durations()

    assert durations.setup == timedelta(seconds=7)
    assert durations.active == timedelta(seconds=20)
    assert durations.total == timedelta(seconds=27)


@pytest.mark.asyncio
async def test_a_recovery_before_the_first_stable_screen_is_setup() -> None:
    clock, timer = await make()
    await clock.advance(5)
    timer.enter(Bucket.RECOVERY)
    await clock.advance(5)
    timer.mark_stable()
    timer.enter(Bucket.ACTIVE)

    assert timer.durations().setup == timedelta(seconds=10)
    assert timer.durations().active == timedelta()


@pytest.mark.asyncio
async def test_recovery_is_free_up_to_the_allowance_and_counts_after_it() -> None:
    clock, timer = await make()
    timer.mark_stable()
    timer.enter(Bucket.ACTIVE)
    await clock.advance(10)
    timer.enter(Bucket.RECOVERY)
    await clock.advance(30)

    assert timer.active_elapsed() == timedelta(seconds=10)
    assert timer.allowance_used_up()

    await clock.advance(15)
    assert timer.active_elapsed() == timedelta(seconds=25)


@pytest.mark.asyncio
async def test_the_final_cold_start_and_teardown_count_only_toward_the_total() -> None:
    clock, timer = await make()
    timer.mark_stable()
    timer.enter(Bucket.ACTIVE)
    await clock.advance(10)
    timer.enter(Bucket.FINAL)
    await clock.advance(40)
    timer.enter(Bucket.TEARDOWN)
    await clock.advance(3)

    durations = timer.durations()

    assert durations.active == timedelta(seconds=10)
    assert durations.total == timedelta(seconds=53)
    assert not timer.allowance_used_up()


@pytest.mark.asyncio
async def test_with_no_stable_screen_setup_runs_to_teardown_and_active_time_is_zero() -> None:
    clock, timer = await make()
    await clock.advance(12)
    timer.enter(Bucket.TEARDOWN)
    await clock.advance(2)

    durations = timer.durations()

    assert not timer.stable_reached
    assert durations.setup == timedelta(seconds=12)
    assert durations.active == timedelta()
    assert durations.total == timedelta(seconds=14)


@pytest.mark.asyncio
async def test_the_budget_is_reached_by_active_time_alone() -> None:
    clock, timer = await make()
    timer.mark_stable()
    timer.enter(Bucket.ACTIVE)
    await clock.advance(99)
    assert not timer.budget_reached()

    await clock.advance(1)
    assert timer.budget_reached()


def test_the_parameters_refuse_what_cannot_be_a_limit() -> None:
    assert SessionParameters().settle_window == 5.0
    with pytest.raises(InvariantViolation, match="settle_window"):
        SessionParameters(settle_window=-1)
    with pytest.raises(InvariantViolation, match="recovery_limit"):
        SessionParameters(recovery_limit=0)
    with pytest.raises(InvariantViolation, match="allowance"):
        SessionParameters(recovery_allowance=timedelta(seconds=-1))
