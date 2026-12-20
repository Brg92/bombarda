# SPDX-License-Identifier: Apache-2.0
"""Bounded waits and the system clock."""

import asyncio
from datetime import timedelta

import pytest

from bombarda.application.session.clock import SystemClock
from bombarda.application.session.waiting import wait_at_most
from tests.fakes.clock import ManualClock, let_tasks_run

pytestmark = pytest.mark.asyncio


async def test_gives_the_result_of_a_call_that_ends_in_time() -> None:
    clock = ManualClock()

    async def call() -> str:
        await clock.sleep(2)
        return "done"

    waiting = asyncio.ensure_future(wait_at_most(clock, 5, call()))
    await let_tasks_run()
    await clock.advance(2)

    assert await waiting == (True, "done")


async def test_cancels_a_call_that_takes_longer() -> None:
    clock = ManualClock()
    started = asyncio.Event()
    cancelled: list[bool] = []

    async def call() -> None:
        started.set()
        try:
            await clock.sleep(60)
        except asyncio.CancelledError:
            cancelled.append(True)
            raise

    waiting = asyncio.ensure_future(wait_at_most(clock, 5, call()))
    await started.wait()
    await clock.advance(5)

    assert await waiting == (False, None)
    assert cancelled == [True]


async def test_raises_what_the_call_raises() -> None:
    clock = ManualClock()

    async def call() -> None:
        raise ValueError("boom")

    with pytest.raises(ValueError, match="boom"):
        await wait_at_most(clock, 5, call())


async def test_cancelling_the_wait_cancels_and_ends_the_call() -> None:
    clock = ManualClock()
    ended: list[str] = []

    async def call() -> None:
        try:
            await clock.sleep(60)
        finally:
            ended.append("call")

    waiting = asyncio.ensure_future(wait_at_most(clock, 5, call()))
    await let_tasks_run()
    waiting.cancel()

    with pytest.raises(asyncio.CancelledError):
        await waiting
    assert ended == ["call"]


async def test_the_manual_clock_gives_utc_time_on_its_own_scale() -> None:
    clock = ManualClock()
    before = clock.utc_now()

    await clock.advance(90)

    assert clock.utc_now() - before == timedelta(seconds=90)
    assert clock.monotonic() == 90
    assert clock.next_deadline() is None


async def test_the_system_clock_reads_time_and_sleeps() -> None:
    clock = SystemClock()
    before = clock.monotonic()

    await clock.sleep(0)

    assert clock.monotonic() >= before
    assert clock.utc_now().utcoffset() == timedelta()
