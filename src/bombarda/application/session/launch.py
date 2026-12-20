# SPDX-License-Identifier: Apache-2.0
"""The launch procedure and the settle window (state machine §2.2, §4.1)."""

from dataclasses import dataclass
from datetime import timedelta
from enum import Enum

from bombarda.application.event_bus import DomainEventBus
from bombarda.application.session.clock import Clock
from bombarda.application.session.executor import CommandExecutor
from bombarda.application.session.intake import CrashIntake
from bombarda.application.session.parameters import SessionParameters
from bombarda.application.session.recorder import LaunchLedger, Recorded
from bombarda.domain.commands import LaunchAppCommand, StopAppCommand
from bombarda.domain.events import AppRestarted, RestartReason
from bombarda.domain.identity import PackageName
from bombarda.domain.ports import DeviceDriver
from bombarda.domain.session_context import SessionContext


class LaunchOutcome(Enum):
    STABLE = "stable"  # the window ended with no current failure and the app running
    CRASHED = "crashed"  # a current failure arrived
    NOT_RUNNING = "not_running"  # the window ended with no failure and no process
    FAILED = "failed"  # the stop or the launch command failed


@dataclass(frozen=True)
class Restart:
    """Why and how often the app is relaunched, for `AppRestarted`."""

    reason: RestartReason
    attempt: int


@dataclass(frozen=True)
class LaunchResult:
    outcome: LaunchOutcome
    recorded: tuple[Recorded, ...]

    @property
    def failures(self) -> tuple[Recorded, ...]:
        """The current failures of this launch."""
        return tuple(r for r in self.recorded if r.current)

    @property
    def in_crash_loop(self) -> bool:
        return any(r.occurrence.facts.in_crash_loop for r in self.failures)


class Launcher:
    """Stop, launch, then wait for a current failure or the end of the window."""

    def __init__(
        self,
        *,
        driver: DeviceDriver,
        context: SessionContext,
        app: PackageName,
        executor: CommandExecutor,
        intake: CrashIntake,
        ledger: LaunchLedger,
        bus: DomainEventBus,
        clock: Clock,
        parameters: SessionParameters,
    ) -> None:
        self._driver = driver
        self._context = context
        self._app = app
        self._executor = executor
        self._intake = intake
        self._ledger = ledger
        self._bus = bus
        self._clock = clock
        self._parameters = parameters

    async def launch(self, restart: Restart | None) -> LaunchResult:
        """Run the procedure once. The force stop is unconditional, also for the first launch."""
        stopped = await self._executor.run(StopAppCommand())
        if stopped.failed:
            return LaunchResult(LaunchOutcome.FAILED, ())
        record = self._ledger.begin(self._clock.utc_now())
        started = await self._executor.run(LaunchAppCommand())
        record.sequence = started.entry.sequence
        record.finished_at = started.entry.finished_at
        if started.failed:
            return LaunchResult(LaunchOutcome.FAILED, tuple(self._intake.ready()))
        if restart is not None:
            self._bus.publish(
                AppRestarted(
                    self._context.id, self._clock.utc_now(), restart.reason, restart.attempt
                )
            )
        recorded = await self._intake.wait(self._parameters.settle_window, stop_on_failure=True)
        if not any(r.current for r in recorded):
            running = await self._driver.is_running(self._context.device.id, self._app)
            recorded += self._intake.ready()
            if not any(r.current for r in recorded):
                if running:
                    record.stable_at = record.finished_at + timedelta(
                        seconds=self._parameters.settle_window
                    )
                    return LaunchResult(LaunchOutcome.STABLE, tuple(recorded))
                return LaunchResult(LaunchOutcome.NOT_RUNNING, tuple(recorded))
        return LaunchResult(LaunchOutcome.CRASHED, tuple(recorded))
