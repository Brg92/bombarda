# SPDX-License-Identifier: Apache-2.0
"""A whole session over fakes, driven on virtual time (state machine §7.2, ADR-0019).

`SessionWorld` builds the device, the driver, the sentinel, the bus, the context and the
orchestrator, and scripts what the device does: "on launch 1 and 2, a Java crash 1 s after the
launch finished" reads as a line. Time moves only when `run` advances the clock to the next
thing that waits, so nothing sleeps for real.
"""

import asyncio
from collections.abc import Callable
from datetime import timedelta
from typing import Any, TypeVar

from bombarda.application.event_bus import DomainEventBus
from bombarda.application.session.bus import session_event_bus
from bombarda.application.session.orchestrator import SessionOrchestrator, VectorFactory
from bombarda.application.session.outcome import SessionOutcome
from bombarda.application.session.parameters import SessionParameters
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.command_history import CommandRingBuffer
from bombarda.domain.commands import ActionCommand, LaunchAppCommand
from bombarda.domain.crash import CaptureGap, CrashKind
from bombarda.domain.events import DomainEvent
from bombarda.domain.identity import SessionId
from bombarda.domain.ports import CrashWatch
from bombarda.domain.secret import Placeholder, Secret
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig
from bombarda.domain.session_context import SessionContext
from tests.fakes.clock import ManualClock, let_tasks_run
from tests.fakes.crash_sentinel import FakeCrashSentinel, FakeCrashWatch
from tests.fakes.device import FakeDevice
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.dummy_app import DUMMY_APP, PACKAGE
from tests.fakes.scripted_vector import ScriptedVector

_E = TypeVar("_E", bound=DomainEvent)


class SessionWorld:
    def __init__(
        self,
        *,
        duration: timedelta = timedelta(seconds=60),
        intensity: IntensityProfile = IntensityProfile.LIGHT,
        navigation: NavigationMode = NavigationMode.BLIND,
        parameters: SessionParameters | None = None,
        script: list[str] | None = None,
        skew: timedelta = timedelta(),
        metadata: AppMetadata = DUMMY_APP,
        history_size: int = 100,
    ) -> None:
        self.clock = ManualClock()
        self.device = FakeDevice(apps=[PACKAGE])
        self.device.host_now = self.clock.utc_now
        self.device.clock_skew = skew
        self.driver = FakeDeviceDriver(self.device)
        self.driver.sleep = self.clock.sleep
        self.sentinel = FakeCrashSentinel(self.device)
        # How many commands had run when the capture opened: it must be none (V-3).
        self.executed_at_open: int | None = None
        real_open = self.sentinel.open

        async def open_and_note(*args: Any) -> CrashWatch:
            self.executed_at_open = len(self.driver.executed)
            return await real_open(*args)

        self.sentinel.open = open_and_note  # type: ignore[method-assign, assignment]
        self.metadata = metadata
        self.secrets = {Placeholder.PASSWORD: Secret("hunter2-secret")}
        config = SessionConfig(
            intensity,
            navigation,
            duration,
            Seed(7),
            history_size=history_size,
            model="m" if navigation is NavigationMode.LLM else None,
        )
        self.context = SessionContext(
            id=SessionId("session-1"),
            config=config,
            device=self.device.info,
            secrets=self.secrets,
            history=CommandRingBuffer.empty(history_size),
        )
        self.bus: DomainEventBus = session_event_bus(self.secrets)
        self.events: list[DomainEvent] = []
        self.bus.subscribe(DomainEvent, self._collect)
        self.vector = ScriptedVector(script) if script is not None else None
        self.prepare_time = 0.0
        self.opened: list[FakeCrashWatch] = []
        self.launches = 0
        self.reports = 0  # the crash reports that reached an open watch
        self._tasks: list[asyncio.Future[None]] = []
        factory: VectorFactory | None = None
        if self.vector is not None:
            vector = self.vector
            factory = lambda _metadata, _config: [vector]  # noqa: E731
        kwargs = {"vectors": factory} if factory is not None else {}
        self.orchestrator = SessionOrchestrator(
            context=self.context,
            driver=self.driver,
            sentinel=self.sentinel,
            bus=self.bus,
            clock=self.clock,
            prepare=self._prepare,
            parameters=parameters,
            **kwargs,
        )
        self.driver.reactions.append(self._react)
        self._on_launch: dict[int, list[Callable[[], None]]] = {}

    # -- scripting ---------------------------------------------------------------------------

    def call_later(self, seconds: float, action: Callable[[], None]) -> None:
        """Run `action` after `seconds` of virtual time."""

        async def later() -> None:
            await self.clock.sleep(seconds)
            action()

        self._tasks.append(asyncio.ensure_future(later()))

    def on_launch(self, number: int, action: Callable[[], None]) -> None:
        """Run `action` when launch `number` (from 1) has finished."""
        self._on_launch.setdefault(number, []).append(action)

    def crash_after_launch(
        self, numbers: tuple[int, ...], seconds: float, kind: CrashKind = CrashKind.JAVA
    ) -> None:
        """A failure `seconds` after the launches `numbers` finished."""
        for number in numbers:
            self.on_launch(number, lambda: self.call_later(seconds, lambda: self.crash(kind)))

    def die_after_launch(self, numbers: tuple[int, ...], seconds: float) -> None:
        """The process is gone `seconds` after the launches `numbers`, and no event says why."""
        for number in numbers:
            self.on_launch(number, lambda: self.call_later(seconds, self.kill_silently))

    def crash(self, kind: CrashKind = CrashKind.JAVA, *, message: str = "boom") -> None:
        """A crash now, on the device clock."""
        self.reports += bool(self.device.listeners)
        self.device.crash(PACKAGE, kind=kind, message=message, occurred_at=self.device.time())

    def report(self, *, seconds_ago: float, kind: CrashKind = CrashKind.JAVA) -> None:
        """A report of a crash that happened `seconds_ago`, without touching the process."""
        when = self.device.time() - timedelta(seconds=seconds_ago)
        self.reports += bool(self.device.listeners)
        self.device.report(PACKAGE, kind=kind, occurred_at=when)

    def report_stale(self) -> None:
        """A report of a failure that happened before the session began: never a current one."""
        self.report(seconds_ago=self.clock.monotonic() + 1)

    def kill_silently(self) -> None:
        self.device.stop(PACKAGE)

    def gap(self, start_ago: float, reconciled: int = 0) -> None:
        now = self.device.time()
        gap = CaptureGap(now - timedelta(seconds=start_ago), now, reconciled)
        for watch in self.opened:
            watch.report_gap(gap)

    def lose_capture(self) -> None:
        self.device.disconnect()

    def commands(self) -> list[ActionCommand]:
        return list(self.driver.executed)

    def count(self, kind: type[ActionCommand]) -> int:
        return sum(isinstance(c, kind) for c in self.driver.executed)

    # -- running -----------------------------------------------------------------------------

    async def run(self, *, limit: int = 20000) -> SessionOutcome:
        """Run the session on virtual time, and end it with the bus delivered."""
        task = asyncio.ensure_future(self.orchestrator.run())
        try:
            return await self.drive(task, limit=limit)
        finally:
            await self.close()

    async def drive(
        self, task: "asyncio.Future[SessionOutcome]", *, limit: int = 20000
    ) -> SessionOutcome:
        """Advance the clock from one waiting moment to the next until `task` is done."""
        for _ in range(limit):
            await let_tasks_run(60)
            if task.done():
                return task.result()
            deadline = self.clock.next_deadline()
            if deadline is None:
                task.cancel()
                raise AssertionError("the session waits for nothing and is not done")
            await self.clock.advance(max(0.0, deadline - self.clock.monotonic()))
        task.cancel()
        raise AssertionError("the session did not end")

    async def close(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        await self.bus.aclose()

    # -- what happened -----------------------------------------------------------------------

    def of(self, kind: type[_E]) -> list[_E]:
        return [event for event in self.events if isinstance(event, kind)]

    # -- internals ---------------------------------------------------------------------------

    async def _collect(self, event: DomainEvent) -> None:
        self.events.append(event)

    async def _prepare(self) -> AppMetadata:
        if self.prepare_time:
            await self.clock.sleep(self.prepare_time)
        return self.metadata

    def _react(self, command: ActionCommand, index: int) -> None:
        if isinstance(command, LaunchAppCommand):
            self.launches += 1
            for action in self._on_launch.get(self.launches, []):
                action()
        for watch in self.device.listeners:
            if isinstance(watch[1], FakeCrashWatch) and watch[1] not in self.opened:
                self.opened.append(watch[1])
