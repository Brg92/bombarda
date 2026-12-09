# SPDX-License-Identifier: Apache-2.0
"""In-process asynchronous event bus (Observer pattern), as decided in ADR-0028.

Every subscription has its own unbounded queue and task, so publishing never waits for a
subscriber and never drops an event. The bus is generic over the event type and belongs to
the event loop it is used on: it is not thread-safe.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from functools import partial
from types import TracebackType
from typing import Generic, Self, TypeAlias, TypeVar

from bombarda.domain.events import DomainEvent

_EventT = TypeVar("_EventT")
_SubscribedT = TypeVar("_SubscribedT")

_Call = Callable[[], Awaitable[None]]

_logger = logging.getLogger(__name__)


class EventBusClosedError(RuntimeError):
    """Publishing or subscribing on a bus that is closing or closed."""


@dataclass(frozen=True)
class SubscriberFailure(Generic[_EventT]):
    """An error raised by a subscriber while handling an event."""

    event: _EventT
    error: BaseException
    subscriber: str


def _log_failure(failure: SubscriberFailure[_EventT]) -> None:
    # The event itself is not logged: it may carry data that must not end up in a log.
    _logger.error(
        "subscriber %s failed on %s",
        failure.subscriber,
        type(failure.event).__name__,
        exc_info=failure.error,
    )


class Subscription:
    """Handle returned by `EventBus.subscribe`."""

    def __init__(self, unsubscribe: Callable[[], None]) -> None:
        self._unsubscribe = unsubscribe

    def unsubscribe(self) -> None:
        """Stop queuing new events; the ones already queued are still delivered.

        Calling it again, or after the bus is closed, does nothing.
        """
        self._unsubscribe()


class _Subscriber(Generic[_EventT]):
    def __init__(self, name: str, route: Callable[[_EventT], _Call | None]) -> None:
        self.name = name
        self.route = route
        # `None` ends the worker once everything queued before it has been handled.
        self.queue: asyncio.Queue[tuple[_EventT, _Call] | None] = asyncio.Queue()
        self.undelivered = 0


class EventBus(Generic[_EventT]):
    """Delivers published events to the subscribers of their type, concurrently.

    Each subscription receives events in publish order. There is no order between
    subscriptions.
    """

    def __init__(
        self, error_handler: Callable[[SubscriberFailure[_EventT]], None] | None = None
    ) -> None:
        self._error_handler: Callable[[SubscriberFailure[_EventT]], None] = (
            error_handler or _log_failure
        )
        # A dict used as an ordered set: the subscribers that receive new events.
        self._subscribers: dict[_Subscriber[_EventT], None] = {}
        # Running tasks, including those still draining after an unsubscribe.
        self._workers: dict[asyncio.Task[None], _Subscriber[_EventT]] = {}
        self._closed = False

    def subscribe(
        self,
        event_type: type[_SubscribedT],
        handler: Callable[[_SubscribedT], Awaitable[None]],
    ) -> Subscription:
        """Call `handler` for every event that is an instance of `event_type`.

        Needs a running event loop. Events published before the call are not delivered.
        """
        if self._closed:
            raise EventBusClosedError("cannot subscribe: the event bus is closed")
        loop = asyncio.get_running_loop()

        def route(event: _EventT) -> _Call | None:
            if isinstance(event, event_type):
                return partial(handler, event)
            return None

        name = getattr(handler, "__qualname__", type(handler).__name__)
        subscriber = _Subscriber(name, route)
        self._subscribers[subscriber] = None
        task = loop.create_task(self._deliver(subscriber), name=f"event-bus:{name}")
        self._workers[task] = subscriber
        task.add_done_callback(self._workers.pop)
        return Subscription(partial(self._remove, subscriber))

    def publish(self, event: _EventT) -> None:
        """Queue `event` for its subscribers and return without waiting for them."""
        if self._closed:
            raise EventBusClosedError("cannot publish: the event bus is closed")
        for subscriber in self._subscribers:
            call = subscriber.route(event)
            if call is not None:
                subscriber.undelivered += 1
                subscriber.queue.put_nowait((event, call))

    async def aclose(self) -> None:
        """Refuse new events, deliver the queued ones and end the subscriber tasks.

        Cancelling the caller abandons the delivery: the tasks are cancelled and awaited
        before the cancellation propagates.
        """
        if asyncio.current_task() in self._workers:
            raise RuntimeError("a subscriber cannot close the event bus: it would wait for itself")
        self._closed = True
        for subscriber in list(self._subscribers):
            self._remove(subscriber)
        if not self._workers:
            return
        try:
            await asyncio.wait(self._workers)
        except asyncio.CancelledError:
            await self._abandon()
            raise

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.aclose()

    def _remove(self, subscriber: _Subscriber[_EventT]) -> None:
        if subscriber in self._subscribers:
            del self._subscribers[subscriber]
            subscriber.queue.put_nowait(None)

    async def _abandon(self) -> None:
        workers = dict(self._workers)
        # Cancelled again while waiting: cancel the tasks again, but never leave them behind.
        while pending := [task for task in workers if not task.done()]:
            for task in pending:
                task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await asyncio.wait(pending)
        for subscriber in workers.values():
            if subscriber.undelivered:
                _logger.warning(
                    "event bus close cancelled: %d event(s) not delivered to %s",
                    subscriber.undelivered,
                    subscriber.name,
                )

    async def _deliver(self, subscriber: _Subscriber[_EventT]) -> None:
        task = asyncio.current_task()
        assert task is not None
        while (item := await subscriber.queue.get()) is not None:
            event, call = item
            try:
                await call()
            except asyncio.CancelledError as error:
                if task.cancelling():
                    raise
                # The handler awaited something that was cancelled: its own failure.
                self._report(SubscriberFailure(event, error, subscriber.name))
            except Exception as error:
                self._report(SubscriberFailure(event, error, subscriber.name))
            subscriber.undelivered -= 1
            if task.cancelling():
                # The handler swallowed the cancellation of this task.
                raise asyncio.CancelledError

    def _report(self, failure: SubscriberFailure[_EventT]) -> None:
        try:
            self._error_handler(failure)
        except Exception:
            _logger.exception("event bus error handler failed for %s", failure.subscriber)


# The bus of a session: the application layer publishes the domain events on it.
DomainEventBus: TypeAlias = EventBus[DomainEvent]
