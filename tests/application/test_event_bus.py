# SPDX-License-Identifier: Apache-2.0
"""Semantics of the asynchronous event bus (ADR-0028).

Tests synchronize on events and barriers, never on time. `asyncio.sleep(0)` appears only to
vary how tasks interleave, never to wait for something to happen.
"""

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TypeVar

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from bombarda.application.event_bus import (
    EventBus,
    EventBusClosedError,
    SubscriberFailure,
)

T = TypeVar("T")

LOGGER = "bombarda.application.event_bus"


@dataclass(frozen=True)
class Event:
    number: int


@dataclass(frozen=True)
class Crash(Event):
    pass


@dataclass(frozen=True)
class FatalCrash(Crash):
    pass


@dataclass(frozen=True)
class Progress(Event):
    pass


def collect(into: list[T]) -> Callable[[T], Awaitable[None]]:
    async def handle(event: T) -> None:
        into.append(event)

    return handle


class Gate:
    """A subscriber that records events but holds each one until the gate is opened."""

    def __init__(self) -> None:
        self.entered = asyncio.Event()
        self.opened = asyncio.Event()
        self.received: list[Event] = []

    async def __call__(self, event: Event) -> None:
        self.entered.set()
        await self.opened.wait()
        self.received.append(event)


async def close_in_background(bus: EventBus[Event]) -> "asyncio.Task[None]":
    """Start `aclose()` in its own task and return once that task is suspended inside it."""
    closing = asyncio.Event()

    async def close() -> None:
        closing.set()
        await bus.aclose()

    task = asyncio.create_task(close())
    # The waiter resumes only after the closer has run up to its first suspension.
    await closing.wait()
    return task


def no_other_task() -> bool:
    return asyncio.all_tasks() == {asyncio.current_task()}


# Delivery


@pytest.mark.asyncio
async def test_delivers_by_type_including_subclasses() -> None:
    everything: list[Event] = []
    crashes: list[Crash] = []
    fatal: list[FatalCrash] = []
    published: list[Event] = [Progress(1), Crash(2), FatalCrash(3), Event(4)]

    async with EventBus[Event]() as bus:
        bus.subscribe(Event, collect(everything))
        bus.subscribe(Crash, collect(crashes))
        bus.subscribe(FatalCrash, collect(fatal))
        for event in published:
            bus.publish(event)

    assert everything == published
    assert crashes == [Crash(2), FatalCrash(3)]
    assert fatal == [FatalCrash(3)]


@pytest.mark.asyncio
async def test_events_published_before_subscribing_are_not_delivered() -> None:
    received: list[Event] = []

    async with EventBus[Event]() as bus:
        bus.publish(Event(1))
        bus.subscribe(Event, collect(received))
        bus.publish(Event(2))

    assert received == [Event(2)]


@pytest.mark.asyncio
async def test_each_subscription_of_the_same_handler_is_independent() -> None:
    received: list[Event] = []
    handler = collect(received)

    async with EventBus[Event]() as bus:
        first = bus.subscribe(Event, handler)
        bus.subscribe(Event, handler)
        bus.publish(Event(1))
        first.unsubscribe()
        bus.publish(Event(2))

    assert sorted(event.number for event in received) == [1, 1, 2]


def test_subscribing_needs_a_running_loop() -> None:
    bus = EventBus[Event]()

    with pytest.raises(RuntimeError, match="no running event loop"):
        bus.subscribe(Event, collect([]))


# Concurrency and ordering


@pytest.mark.asyncio
async def test_slow_subscriber_blocks_neither_publish_nor_other_subscribers() -> None:
    slow = Gate()
    fast: list[Event] = []
    fast_done = asyncio.Event()
    events = [Event(number) for number in range(100)]

    async def handle_fast(event: Event) -> None:
        fast.append(event)
        if len(fast) == len(events):
            fast_done.set()

    async with asyncio.timeout(5), EventBus[Event]() as bus:
        bus.subscribe(Event, slow)
        bus.subscribe(Event, handle_fast)
        for event in events:
            bus.publish(event)

        await fast_done.wait()
        assert fast == events
        assert slow.received == []
        slow.opened.set()

    assert slow.received == events


@pytest.mark.asyncio
async def test_subscribers_run_concurrently() -> None:
    # Each handler waits for the other one: delivering one after the other would never end.
    barrier = asyncio.Barrier(2)
    met: list[str] = []

    async def left(event: Event) -> None:
        await barrier.wait()
        met.append("left")

    async def right(event: Event) -> None:
        await barrier.wait()
        met.append("right")

    async with asyncio.timeout(5), EventBus[Event]() as bus:
        bus.subscribe(Event, left)
        bus.subscribe(Event, right)
        bus.publish(Event(1))

    assert sorted(met) == ["left", "right"]


event_types = st.sampled_from([Event, Crash, FatalCrash, Progress])
yields = st.lists(st.integers(min_value=0, max_value=3), min_size=1, max_size=5)


@pytest.mark.asyncio
@settings(deadline=None)
@given(
    published=st.lists(st.tuples(event_types, st.booleans()), max_size=30),
    subscribers=st.lists(st.tuples(event_types, yields), min_size=1, max_size=5),
)
async def test_every_subscriber_receives_its_events_in_publish_order(
    published: list[tuple[type[Event], bool]],
    subscribers: list[tuple[type[Event], list[int]]],
) -> None:
    events = [event_type(number) for number, (event_type, _) in enumerate(published)]
    received: list[list[Event]] = [[] for _ in subscribers]

    def handler(into: list[Event], pattern: list[int]) -> Callable[[Event], Awaitable[None]]:
        async def handle(event: Event) -> None:
            for _ in range(pattern[event.number % len(pattern)]):
                await asyncio.sleep(0)
            into.append(event)

        return handle

    async with EventBus[Event]() as bus:
        for into, (event_type, pattern) in zip(received, subscribers, strict=True):
            bus.subscribe(event_type, handler(into, pattern))
        for event, (_, publisher_yields) in zip(events, published, strict=True):
            bus.publish(event)
            if publisher_yields:
                await asyncio.sleep(0)

    for into, (event_type, _) in zip(received, subscribers, strict=True):
        assert into == [event for event in events if isinstance(event, event_type)]
    assert no_other_task()


@pytest.mark.asyncio
async def test_event_published_by_a_handler_is_queued_behind_the_published_ones() -> None:
    received: list[Event] = []

    async with asyncio.timeout(5), EventBus[Event]() as bus:
        followed_up = asyncio.Event()

        async def react(crash: Crash) -> None:
            bus.publish(Progress(3))
            followed_up.set()

        bus.subscribe(Event, collect(received))
        bus.subscribe(Crash, react)
        bus.publish(Crash(1))
        bus.publish(Event(2))
        await followed_up.wait()

    assert received == [Crash(1), Event(2), Progress(3)]


# Failing subscribers


@pytest.mark.asyncio
async def test_failing_subscriber_is_reported_and_keeps_receiving() -> None:
    failures: list[SubscriberFailure[Event]] = []
    attempted: list[Event] = []
    other: list[Event] = []
    error = ValueError("boom")

    async def failing(event: Event) -> None:
        attempted.append(event)
        raise error

    async with EventBus[Event](failures.append) as bus:
        bus.subscribe(Event, failing)
        bus.subscribe(Event, collect(other))
        bus.publish(Event(1))
        bus.publish(Event(2))

    assert attempted == other == [Event(1), Event(2)]
    assert [failure.event for failure in failures] == [Event(1), Event(2)]
    assert all(failure.error is error for failure in failures)
    assert all(failure.subscriber.endswith("failing") for failure in failures)


@pytest.mark.asyncio
async def test_default_error_handler_logs_the_error_without_the_event_content(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def failing(event: Event) -> None:
        raise ValueError("boom")

    with caplog.at_level(logging.ERROR, logger=LOGGER):
        async with EventBus[Event]() as bus:
            bus.subscribe(Event, failing)
            bus.publish(Crash(4242))

    [record] = caplog.records
    assert record.getMessage().endswith("failing failed on Crash")
    assert "4242" not in caplog.text
    assert record.exc_info is not None
    assert isinstance(record.exc_info[1], ValueError)


@pytest.mark.asyncio
async def test_cancellation_raised_by_a_handler_is_an_ordinary_failure() -> None:
    failures: list[SubscriberFailure[Event]] = []
    attempted: list[Event] = []

    async def awaits_a_cancelled_future(event: Event) -> None:
        attempted.append(event)
        future: asyncio.Future[None] = asyncio.get_running_loop().create_future()
        future.cancel()
        await future

    async with EventBus[Event](failures.append) as bus:
        bus.subscribe(Event, awaits_a_cancelled_future)
        bus.publish(Event(1))
        bus.publish(Event(2))

    assert attempted == [Event(1), Event(2)]
    assert [type(failure.error) for failure in failures] == [asyncio.CancelledError] * 2


@pytest.mark.asyncio
async def test_failing_error_handler_does_not_stop_delivery(
    caplog: pytest.LogCaptureFixture,
) -> None:
    attempted: list[Event] = []

    def broken_error_handler(failure: SubscriberFailure[Event]) -> None:
        raise RuntimeError("the error handler is broken")

    async def failing(event: Event) -> None:
        attempted.append(event)
        raise ValueError("boom")

    with caplog.at_level(logging.ERROR, logger=LOGGER):
        async with EventBus[Event](broken_error_handler) as bus:
            bus.subscribe(Event, failing)
            bus.publish(Event(1))
            bus.publish(Event(2))

    assert attempted == [Event(1), Event(2)]
    assert caplog.text.count("event bus error handler failed") == 2


# Unsubscribing


@pytest.mark.asyncio
async def test_unsubscribe_stops_new_events_and_delivers_the_queued_ones() -> None:
    gate = Gate()

    async with asyncio.timeout(5), EventBus[Event]() as bus:
        subscription = bus.subscribe(Event, gate)
        bus.publish(Event(1))
        bus.publish(Event(2))
        await gate.entered.wait()
        subscription.unsubscribe()
        subscription.unsubscribe()
        bus.publish(Event(3))
        gate.opened.set()

    assert gate.received == [Event(1), Event(2)]
    subscription.unsubscribe()
    assert no_other_task()


@pytest.mark.asyncio
async def test_handler_can_unsubscribe_itself() -> None:
    received: list[Event] = []
    handled = asyncio.Event()

    async with asyncio.timeout(5), EventBus[Event]() as bus:

        async def once(event: Event) -> None:
            received.append(event)
            subscription.unsubscribe()
            handled.set()

        subscription = bus.subscribe(Event, once)
        bus.publish(Event(1))
        await handled.wait()
        bus.publish(Event(2))

    assert received == [Event(1)]


# Closing


@pytest.mark.asyncio
async def test_close_delivers_pending_events_and_ends_the_tasks() -> None:
    gate = Gate()
    bus = EventBus[Event]()
    bus.subscribe(Event, gate)
    events = [Event(number) for number in range(20)]
    for event in events:
        bus.publish(event)

    async with asyncio.timeout(5):
        closing = await close_in_background(bus)
        assert not closing.done()
        gate.opened.set()
        await closing

    assert gate.received == events
    assert no_other_task()


@pytest.mark.asyncio
async def test_publish_and_subscribe_raise_while_closing_and_after() -> None:
    gate = Gate()
    bus = EventBus[Event]()
    bus.subscribe(Event, gate)
    bus.publish(Event(1))

    async with asyncio.timeout(5):
        closing = await close_in_background(bus)
        with pytest.raises(EventBusClosedError):
            bus.publish(Event(2))
        with pytest.raises(EventBusClosedError):
            bus.subscribe(Event, collect([]))
        gate.opened.set()
        await closing

    with pytest.raises(EventBusClosedError):
        bus.publish(Event(3))
    with pytest.raises(EventBusClosedError):
        bus.subscribe(Event, collect([]))
    assert gate.received == [Event(1)]


@pytest.mark.asyncio
async def test_closing_twice_and_concurrently_is_harmless() -> None:
    gate = Gate()
    bus = EventBus[Event]()
    bus.subscribe(Event, gate)
    bus.publish(Event(1))

    async with asyncio.timeout(5):
        first = await close_in_background(bus)
        second = await close_in_background(bus)
        gate.opened.set()
        await asyncio.gather(first, second)
        await bus.aclose()

    assert gate.received == [Event(1)]


@pytest.mark.asyncio
async def test_context_manager_delivers_pending_events_when_the_body_raises() -> None:
    received: list[Event] = []
    bus = EventBus[Event]()

    async def failing_body() -> None:
        async with bus:
            bus.subscribe(Event, collect(received))
            bus.publish(Event(1))
            raise ValueError("body")

    with pytest.raises(ValueError, match="body"):
        await failing_body()

    assert received == [Event(1)]
    with pytest.raises(EventBusClosedError):
        bus.publish(Event(2))


@pytest.mark.asyncio
async def test_handler_cannot_close_the_bus() -> None:
    failures: list[SubscriberFailure[Event]] = []

    async with asyncio.timeout(5), EventBus[Event](failures.append) as bus:

        async def closes(event: Event) -> None:
            await bus.aclose()

        bus.subscribe(Event, closes)
        bus.publish(Event(1))
        bus.publish(Event(2))

    assert [str(failure.error) for failure in failures] == [
        "a subscriber cannot close the event bus: it would wait for itself"
    ] * 2


# Cancellation


@pytest.mark.asyncio
async def test_cancelling_the_body_of_the_context_manager_still_delivers() -> None:
    gate = Gate()
    inside = asyncio.Event()

    async def owner() -> None:
        async with EventBus[Event]() as bus:
            bus.subscribe(Event, gate)
            bus.publish(Event(1))
            inside.set()
            await asyncio.Event().wait()

    async with asyncio.timeout(5):
        task = asyncio.create_task(owner())
        await inside.wait()
        await gate.entered.wait()
        task.cancel()
        gate.opened.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    assert gate.received == [Event(1)]
    assert no_other_task()


@pytest.mark.asyncio
async def test_cancelling_close_leaves_no_task_and_reports_the_lost_events(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stuck = Gate()
    idle: list[Event] = []
    bus = EventBus[Event]()
    bus.subscribe(Event, stuck)
    bus.subscribe(Crash, collect(idle))
    bus.publish(Event(1))
    bus.publish(Event(2))
    bus.publish(Event(3))

    async with asyncio.timeout(5):
        await stuck.entered.wait()
        closing = await close_in_background(bus)
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing

    assert no_other_task()
    assert stuck.received == []
    assert [record.getMessage() for record in caplog.records] == [
        "event bus close cancelled: 3 event(s) not delivered to Gate"
    ]
    with pytest.raises(EventBusClosedError):
        bus.publish(Event(4))


@pytest.mark.asyncio
async def test_timeout_around_close_bounds_a_stuck_subscriber() -> None:
    bus = EventBus[Event]()
    bus.subscribe(Event, Gate())
    bus.publish(Event(1))

    with pytest.raises(TimeoutError):
        async with asyncio.timeout(0):
            await bus.aclose()

    assert no_other_task()


@pytest.mark.asyncio
async def test_handler_that_swallows_cancellation_and_returns_gets_nothing_more(
    caplog: pytest.LogCaptureFixture,
) -> None:
    started: list[Event] = []
    entered = asyncio.Event()

    async def swallows(event: Event) -> None:
        started.append(event)
        entered.set()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.Event().wait()

    bus = EventBus[Event]()
    bus.subscribe(Event, swallows)
    bus.publish(Event(1))
    bus.publish(Event(2))

    async with asyncio.timeout(5):
        await entered.wait()
        closing = await close_in_background(bus)
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing

    assert started == [Event(1)]
    assert "1 event(s) not delivered" in caplog.text
    assert no_other_task()


@pytest.mark.asyncio
async def test_cancelling_close_again_interrupts_a_handler_that_resists() -> None:
    entered = asyncio.Event()
    resisting = asyncio.Event()

    async def resists_once(event: Event) -> None:
        entered.set()
        with contextlib.suppress(asyncio.CancelledError):
            await asyncio.Event().wait()
        resisting.set()
        await asyncio.Event().wait()

    bus = EventBus[Event]()
    bus.subscribe(Event, resists_once)
    bus.publish(Event(1))

    async with asyncio.timeout(5):
        await entered.wait()
        closing = await close_in_background(bus)
        closing.cancel()
        await resisting.wait()
        assert not closing.done()
        closing.cancel()
        with pytest.raises(asyncio.CancelledError):
            await closing

    assert no_other_task()
