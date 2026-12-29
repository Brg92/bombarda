# SPDX-License-Identifier: Apache-2.0
"""The session orchestrator: the reduced state machine of `--blind` in M3 (ADR-0056).

`BOOTSTRAP`, `STRESSING`, `RECOVERING` and `TEARDOWN` of docs/07-state-machine.md, with the
transitions T1, T2, T4, T5, T13, T15, T16, T18-T26 and T28. `INFILTRATING`, `EXPLORING` and
the navigator belong to M5. One coroutine drives the machine and is the only writer of the
context; the current state is the orchestrator's own (SM-9).
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass

from bombarda.application.event_bus import DomainEventBus
from bombarda.application.session.bus import log_masked_traceback
from bombarda.application.session.clock import Clock
from bombarda.application.session.executor import CommandExecutor, Executed
from bombarda.application.session.feed import CrashFeed
from bombarda.application.session.intake import CrashIntake
from bombarda.application.session.launch import Launcher, LaunchOutcome, LaunchResult, Restart
from bombarda.application.session.outcome import SessionOutcome
from bombarda.application.session.pacing import Pacer
from bombarda.application.session.parameters import SessionParameters
from bombarda.application.session.recorder import (
    ClockOffset,
    CrashRecorder,
    LaunchLedger,
    Recorded,
)
from bombarda.application.session.stressing import StressPlan
from bombarda.application.session.timer import Bucket, SessionTimer
from bombarda.application.session.vectors import (
    IMPLEMENTED_VECTORS,
    Vector,
    default_vectors,
)
from bombarda.application.session.waiting import reap, wait_at_most
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.commands import ActionCommand, SendIntentCommand, StopAppCommand
from bombarda.domain.crash import CrashKind
from bombarda.domain.crash_group import group_crashes
from bombarda.domain.errors import BombardaError, DeviceUnavailable, PortError, UnsupportedCommand
from bombarda.domain.events import (
    EndReason,
    PhaseChanged,
    RestartReason,
    SessionEnded,
    SessionPhase,
    SessionStarted,
    SessionTimeout,
)
from bombarda.domain.intent import ComponentKind
from bombarda.domain.ports import CrashSentinel, CrashWatch, DeviceDriver
from bombarda.domain.secret import mask_secrets
from bombarda.domain.session_config import NavigationMode, SessionConfig
from bombarda.domain.session_context import SessionContext
from bombarda.domain.text import one_line

_logger = logging.getLogger(__name__)

PrepareTarget = Callable[[], Awaitable[AppMetadata]]
VectorFactory = Callable[[AppMetadata, SessionConfig], Sequence[Vector]]


class NavigationNotAvailable(BombardaError):
    """The session asks for a way of moving through the app that does not exist yet."""


class SessionFailed(BombardaError):
    """`TEARDOWN` raised, so there is no outcome. The message is masked (ADR-0058)."""


class CommandsFailing(BombardaError):
    """Too many commands in a row failed: the tool, not the app, is broken (state machine §5.5)."""


@dataclass(frozen=True)
class _Stress:
    """Go to `STRESSING`."""


@dataclass(frozen=True)
class _Recover:
    """Go to `RECOVERING`. A final cold start ends the session with `pending` when it is stable."""

    reason: RestartReason
    final: bool = False
    pending: EndReason | None = None


@dataclass(frozen=True)
class _End:
    """Go to `TEARDOWN`."""

    reason: EndReason


_Next = _Stress | _Recover | _End


class SessionOrchestrator:
    """Drives one session of `--blind` and returns its outcome.

    The caller builds the `SessionContext` (it needs the device), the ports, the bus (see
    `session_event_bus`), a clock and a `prepare` step that installs or pulls the app and returns
    its metadata: it runs in `BOOTSTRAP`, so it counts as setup time. `run` may be called once.
    `interrupt` is for the signal handler of the CLI.
    """

    def __init__(
        self,
        *,
        context: SessionContext,
        driver: DeviceDriver,
        sentinel: CrashSentinel,
        bus: DomainEventBus,
        clock: Clock,
        prepare: PrepareTarget,
        parameters: SessionParameters | None = None,
        vectors: VectorFactory = default_vectors,
    ) -> None:
        if context.config.navigation is not NavigationMode.BLIND:
            raise NavigationNotAvailable(
                "navigation with a model arrives in a later milestone: run with --blind"
            )
        self._context = context
        self._driver = driver
        self._sentinel = sentinel
        self._bus = bus
        self._clock = clock
        self._prepare = prepare
        self._parameters = parameters or SessionParameters()
        self._vectors = vectors
        self._started = False
        self._phase: SessionPhase | None = None
        self._interrupted = False
        self._hurry = asyncio.Event()
        self._activity: asyncio.Future[EndReason] | None = None
        # Built by BOOTSTRAP.
        self._executor: CommandExecutor | None = None
        self._watch: CrashWatch | None = None
        self._feed: CrashFeed | None = None
        self._intake: CrashIntake | None = None
        self._recorder: CrashRecorder | None = None
        self._launcher: Launcher | None = None
        self._plan = StressPlan(())
        self._pacer = Pacer(self._parameters.intent_interval)
        self._offset = ClockOffset()
        self._timer: SessionTimer | None = None
        # The counters of the machine.
        self._unstable = 0  # consecutive launches that did not reach a stable screen
        self._attempts = 0  # consecutive restarts, for `AppRestarted`
        self._loop = False  # a current failure was `in_crash_loop`
        self._failed_commands = 0
        self._refused_intents = 0
        self._refused_service_intents = 0
        self._executed = 0
        self._timeout_announced = False
        self._error: str | None = None

    def interrupt(self) -> None:
        """Ask the session to end with `INTERRUPTED` (T22).

        The first call cancels what the session is doing, and `TEARDOWN` follows. A later call
        only shortens the optional waits of `TEARDOWN`.
        """
        if self._interrupted:
            self._hurry.set()
            return
        self._interrupted = True
        if self._activity is not None and not self._activity.done():
            self._activity.cancel()

    async def run(self) -> SessionOutcome:
        """Run the session to its end.

        An unexpected error ends it with `ERROR`: its traceback is logged masked, and the outcome
        says why (ADR-0058). Raise `SessionFailed` when `TEARDOWN` itself raises, and
        `CancelledError` when the awaiting task is cancelled, after `TEARDOWN`.
        """
        if self._started:
            raise RuntimeError("a session runs once")
        self._started = True
        context = self._context
        allowance = self._parameters.recovery_allowance or context.config.active_duration
        self._timer = SessionTimer(self._clock, context.config.active_duration, allowance)
        self._enter(SessionPhase.BOOTSTRAP)
        activity = asyncio.ensure_future(self._drive())
        self._activity = activity
        if self._interrupted:
            activity.cancel()
        cancelled = False
        try:
            reason = await activity
        except asyncio.CancelledError:
            reason = EndReason.INTERRUPTED
            task = asyncio.current_task()
            cancelled = task is not None and task.cancelling() > 0
        except Exception as error:
            reason = EndReason.ERROR
            log_masked_traceback(_logger, "the session failed unexpectedly", error, context.secrets)
            self._error = self._reason_of(error)
        teardown = asyncio.ensure_future(self._teardown(reason))
        while not teardown.done():
            try:
                await asyncio.wait({teardown})
            except asyncio.CancelledError:
                # Cancelled while tearing down: hurry the optional waits, never skip the rest.
                cancelled = True
                self._hurry.set()
        broken = teardown.exception()
        if isinstance(broken, Exception):
            log_masked_traceback(
                _logger, "the teardown of the session failed", broken, context.secrets
            )
            # Raised outside an `except`, so that no unmasked error comes along as its context.
            raise SessionFailed(self._reason_of(broken))
        outcome = teardown.result()
        if cancelled:
            raise asyncio.CancelledError
        return outcome

    # -- the machine -------------------------------------------------------------------------

    async def _drive(self) -> EndReason:
        try:
            step = await self._bootstrap()
            while not isinstance(step, _End):
                if isinstance(step, _Stress):
                    step = await self._stressing()
                else:
                    step = await self._recovering(step)
            return step.reason
        except (PortError, CommandsFailing) as error:
            self._error = self._reason_of(error)
            return EndReason.ERROR

    async def _bootstrap(self) -> _Next:
        """T1: prepare, measure the clocks, open the watch, announce, launch (§2.3)."""
        context = self._context
        metadata = await self._prepare()
        context.app = metadata
        executor = CommandExecutor(self._driver, context, metadata.package, self._bus, self._clock)
        self._executor = executor
        self._offset = await self._measure_offset()
        # Open before the first launch: no startup crash can be missed (V-3).
        watch = await self._sentinel.open(context.device.id, metadata.package, context.secrets)
        self._watch = watch
        self._feed = CrashFeed(watch)
        self._feed.start()
        ledger = LaunchLedger()
        self._recorder = CrashRecorder(
            context, self._bus, self._clock, ledger, self._offset, self._parameters
        )
        self._intake = CrashIntake(self._feed, self._recorder, self._clock)
        self._launcher = Launcher(
            driver=self._driver,
            context=context,
            app=metadata.package,
            executor=executor,
            intake=self._intake,
            ledger=ledger,
            bus=self._bus,
            clock=self._clock,
            parameters=self._parameters,
        )
        self._plan = StressPlan(self._vectors(metadata, context.config))
        self._bus.publish(
            SessionStarted(
                context.id, self._clock.utc_now(), context.config, context.device, metadata
            )
        )
        result = await self._launcher.launch(None)
        self._see(result.recorded)
        if result.outcome is LaunchOutcome.STABLE:
            self._stable()
            return _Stress()
        self._unstable += 1
        return _Recover(_restart_reason(result))

    async def _stressing(self) -> _Next:
        """Run the vectors until a failure, the end of the budget or nothing left to try."""
        assert self._timer is not None
        assert self._intake is not None
        assert self._executor is not None
        self._enter(SessionPhase.STRESSING)
        self._timer.enter(Bucket.ACTIVE)
        recorded: list[Recorded] = []
        while True:
            recorded += self._intake.ready()
            self._see(recorded)
            self._sync_active()
            if self._timer.budget_reached():
                return self._timeout()
            failure = _first_failure(recorded)
            if failure is not None:
                self._plan.after_failure(failure.resume_after, paced=failure.paced)
                return _Recover(_failure_reason(failure))
            recorded = []
            picked = self._plan.next()
            if picked is None:
                return _Recover(RestartReason.PLANNED, final=True, pending=EndReason.EXHAUSTED)
            vector, step = picked
            if step.command is None:
                return _Recover(RestartReason.PLANNED)
            paced = self._plan.paced(vector, step)
            now = self._clock.monotonic()
            pause = self._pacer.pause(step.command, now, paced=paced)
            if pause > 0:
                # A failure ends the wait, and the held step is given back.
                self._plan.hold(vector, step)
                recorded = await self._intake.wait(pause, stop_on_failure=True)
                continue
            self._pacer.sent(step.command, now, paced=paced)
            try:
                executed = await self._executor.run(step.command)
            except UnsupportedCommand as error:
                _logger.warning("the %s vector is disabled: %s", vector.name, error)
                self._plan.disable(vector)
                continue
            self._executed += 1
            self._plan.issued(vector, step, executed.entry.sequence)
            self._count_failure(step.command, executed)

    async def _recovering(self, step: _Recover) -> _Next:
        """Stop and launch again until the app is stable, or a limit says it cannot be."""
        assert self._timer is not None
        assert self._intake is not None
        assert self._launcher is not None
        self._enter(SessionPhase.RECOVERING)
        self._timer.enter(Bucket.FINAL if step.final else Bucket.RECOVERY)
        self._sync_active()
        reason = step.reason
        # What the dead process still reports is recorded and never causes a second recovery.
        self._intake.ready()
        if step.final:
            await self._intake.wait(self._parameters.drain, stop_on_failure=False)
        while True:
            if self._loop or self._unstable >= self._parameters.recovery_limit:
                return _End(EndReason.CRASH_LOOP)
            self._attempts += 1
            result = await self._launcher.launch(Restart(reason, self._attempts))
            self._see(result.recorded)
            self._sync_active()
            if result.outcome is LaunchOutcome.STABLE:
                self._stable()
                if step.final:
                    assert step.pending is not None
                    return _End(step.pending)
                if self._timer.budget_reached():
                    # The launch in progress served as the final cold start (§5.9).
                    self._announce_timeout()
                    return _End(EndReason.TIMEOUT)
                return _Stress()
            self._unstable += 1
            reason = _restart_reason(result, reason)

    async def _teardown(self, reason: EndReason) -> SessionOutcome:
        """Force stop, close the watch, group the crashes, publish `SessionEnded` once (§5.7)."""
        assert self._timer is not None
        context = self._context
        self._enter(SessionPhase.TEARDOWN)
        self._timer.enter(Bucket.TEARDOWN)
        self._sync_active()
        if self._executor is not None:
            await self._step("force stop", self._executor.run(StopAppCommand()))
        if self._watch is not None:
            if self._intake is not None:
                self._intake.closing = True
            await self._step("close the crash capture", self._watch.close())
            if self._intake is not None:
                await self._step("record what the capture still yields", self._drain())
        if self._feed is not None:
            await self._step("end the crash feed", self._feed.stop())
        try:
            context.crashes = group_crashes(context.occurrences)
        except Exception:
            _logger.exception("the crashes could not be grouped")
        durations = self._timer.durations()
        context.active_elapsed = durations.active
        self._bus.publish(
            SessionEnded(
                context.id,
                self._clock.utc_now(),
                reason,
                durations.setup,
                durations.active,
                durations.total,
            )
        )
        coverage = self._plan.coverage()
        return SessionOutcome(
            reason=reason,
            setup_time=durations.setup,
            active_time=durations.active,
            total_time=durations.total,
            executed_commands=self._executed,
            has_findings=any(o.event.kind.is_failure for o in context.occurrences),
            allowance_used_up=self._timer.allowance_used_up(),
            coverage=coverage,
            unavailable_vectors=tuple(
                sorted(
                    context.config.intensity.vectors - IMPLEMENTED_VECTORS,
                    key=lambda vector: vector.value,
                )
            ),
            disabled_vectors=self._plan.disabled,
            clock_offset=self._offset.offset,
            clock_uncertainty=self._offset.uncertainty,
            error=self._error,
            refused_intents=self._refused_intents,
            refused_service_intents=self._refused_service_intents,
        )

    # -- helpers -----------------------------------------------------------------------------

    def _enter(self, phase: SessionPhase) -> None:
        """Announce a change of state; staying in `RECOVERING` (T18) is not a change."""
        if phase is self._phase:
            return
        previous, self._phase = self._phase, phase
        self._bus.publish(PhaseChanged(self._context.id, self._clock.utc_now(), previous, phase))

    def _sync_active(self) -> None:
        assert self._timer is not None
        self._context.active_elapsed = self._timer.active_elapsed()

    def _stable(self) -> None:
        """A stable screen: the counters start again and the first one ends setup."""
        assert self._timer is not None
        self._unstable = 0
        self._attempts = 0
        self._loop = False
        self._timer.mark_stable()

    def _see(self, recorded: Sequence[Recorded]) -> None:
        """Note a crash loop that a current failure shows (§5.2)."""
        if any(r.current and r.occurrence.facts.in_crash_loop for r in recorded):
            self._loop = True

    def _timeout(self) -> _Next:
        """T21: no more commands; the final cold start follows."""
        self._announce_timeout()
        return _Recover(RestartReason.PLANNED, final=True, pending=EndReason.TIMEOUT)

    def _announce_timeout(self) -> None:
        assert self._timer is not None
        if not self._timeout_announced:
            self._timeout_announced = True
            at = self._clock.utc_now()
            self._bus.publish(SessionTimeout(self._context.id, at, self._timer.active_elapsed()))

    def _count_failure(self, command: ActionCommand, executed: Executed) -> None:
        """Five failed commands in a row end the session; a refused intent is no failure."""
        if isinstance(command, SendIntentCommand) and executed.failed and not executed.raised:
            assert self._recorder is not None
            self._recorder.refused(executed.entry.sequence)
            self._refused_intents += 1
            component = command.intent.component
            if component is not None and component.kind is ComponentKind.SERVICE:
                self._refused_service_intents += 1
        broken = executed.raised or (executed.failed and not isinstance(command, SendIntentCommand))
        self._failed_commands = self._failed_commands + 1 if broken else 0
        if self._failed_commands >= self._parameters.failed_command_limit:
            raise CommandsFailing(f"{self._failed_commands} commands failed in a row")

    async def _measure_offset(self) -> ClockOffset:
        """Bracket the device clock with two readings of the host's (SM-12)."""
        before = self._clock.utc_now()
        try:
            device_time = await self._driver.device_time(self._context.device.id)
        except DeviceUnavailable:
            raise
        except PortError as error:
            _logger.warning("the clock of the device could not be read: %s", one_line(str(error)))
            return ClockOffset()
        after = self._clock.utc_now()
        half = (after - before) / 2
        return ClockOffset(device_time - (before + half), half)

    async def _step(self, name: str, call: Awaitable[object]) -> None:
        """One step of `TEARDOWN`: its own timeout, and a failure never skips the next one."""
        try:
            finished, _ = await wait_at_most(self._clock, self._parameters.step_timeout, call)
        except Exception as error:
            _logger.warning(
                "teardown step failed (%s): %s", name, one_line(self._masked(repr(error)))
            )
            return
        if not finished:
            _logger.warning("teardown step timed out (%s)", name)

    async def _drain(self) -> None:
        """Record what the closed watch still yields; a second interrupt cuts it short."""
        assert self._intake is not None
        finish = asyncio.ensure_future(self._intake.finish())
        hurry = asyncio.ensure_future(self._hurry.wait())
        try:
            await asyncio.wait({finish, hurry}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            finish.cancel()
            hurry.cancel()
            await reap(finish, hurry)

    def _reason_of(self, error: BaseException) -> str:
        """Why `error` happened, on one line and masked."""
        return one_line(self._masked(str(error) or type(error).__name__))

    def _masked(self, text: str) -> str:
        return mask_secrets(text, self._context.secrets)


def _first_failure(recorded: Sequence[Recorded]) -> Recorded | None:
    failures = [r for r in recorded if r.current]
    return min(failures, key=lambda r: r.occurrence.event.occurred_at, default=None)


def _failure_reason(failure: Recorded) -> RestartReason:
    if failure.occurrence.event.kind is CrashKind.ANR:
        return RestartReason.AFTER_HANG
    return RestartReason.AFTER_CRASH


def _restart_reason(
    result: LaunchResult, default: RestartReason = RestartReason.AFTER_CRASH
) -> RestartReason:
    """Why the next launch happens: after the failure that was seen, else as before."""
    failure = _first_failure(result.recorded)
    return _failure_reason(failure) if failure is not None else default


__all__ = [
    "CommandsFailing",
    "NavigationNotAvailable",
    "PrepareTarget",
    "SessionFailed",
    "SessionOrchestrator",
    "VectorFactory",
]
