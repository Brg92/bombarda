# SPDX-License-Identifier: Apache-2.0
"""Crashes become occurrences with their facts and history (state machine §3 "Record", §4.2).

Every time is converted from the device clock to host time when the event is received, so one
clock rules inside the session (ADR-0050, ADR-0056).
"""

from dataclasses import dataclass, replace
from datetime import datetime, timedelta

from bombarda.application.event_bus import DomainEventBus
from bombarda.application.session.clock import Clock
from bombarda.application.session.parameters import SessionParameters
from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.commands import LaunchAppCommand, SendIntentCommand
from bombarda.domain.crash import CaptureGap, CrashEvent
from bombarda.domain.crash_attribution import attribute
from bombarda.domain.crash_facts import CrashFacts, TriggerClass
from bombarda.domain.crash_group import CrashOccurrence
from bombarda.domain.crash_signature import signature_of
from bombarda.domain.events import CrashDetected, CrashStreamGap
from bombarda.domain.session_context import SessionContext


@dataclass(frozen=True)
class ClockOffset:
    """How far the device clock is ahead of the host clock, and how sure that figure is."""

    offset: timedelta = timedelta()
    uncertainty: timedelta | None = None  # `None`: the offset was not measured

    def to_host(self, moment: datetime) -> datetime:
        return moment - self.offset


@dataclass
class LaunchRecord:
    """What the machine keeps about one launch: the ring buffer can drop its command (§4.2)."""

    index: int
    started_at: datetime
    sequence: int | None = None
    finished_at: datetime | None = None
    stable_at: datetime | None = None
    launch_only_failure: bool = False


class LaunchLedger:
    def __init__(self) -> None:
        self._records: list[LaunchRecord] = []

    def begin(self, started_at: datetime) -> LaunchRecord:
        record = LaunchRecord(len(self._records) + 1, started_at)
        self._records.append(record)
        return record

    @property
    def latest(self) -> LaunchRecord | None:
        return self._records[-1] if self._records else None

    def of_sequence(self, sequence: int) -> LaunchRecord | None:
        return next((r for r in reversed(self._records) if r.sequence == sequence), None)

    def before(self, record: LaunchRecord) -> LaunchRecord | None:
        return self._records[record.index - 2] if record.index >= 2 else None


@dataclass(frozen=True)
class Recorded:
    """A crash that was recorded. `current` is a failure of the latest launch (V-7).

    `resume_after` and `paced` say what to send again after it (`Attribution`).
    """

    occurrence: CrashOccurrence
    current: bool
    resume_after: int | None
    paced: bool


class CrashRecorder:
    def __init__(
        self,
        context: SessionContext,
        bus: DomainEventBus,
        clock: Clock,
        ledger: LaunchLedger,
        offset: ClockOffset,
        parameters: SessionParameters,
    ) -> None:
        self._context = context
        self._bus = bus
        self._clock = clock
        self._ledger = ledger
        self._offset = offset
        self._settle_window = timedelta(seconds=parameters.settle_window)
        self._interval = timedelta(seconds=parameters.intent_interval)
        self._refused: set[int] = set()

    def refused(self, sequence: int) -> None:
        """The system answered that it did not deliver the Intent of `sequence`."""
        self._refused.add(sequence)

    def record(self, raw: CrashEvent) -> Recorded:
        """Save the crash in the context, then publish it (ADR-0028)."""
        app = self._context.app
        assert app is not None, "a crash is recorded after BOOTSTRAP has the app"
        event = replace(raw, occurred_at=self._offset.to_host(raw.occurred_at))
        history = self._context.history
        entries = history.until(event.occurred_at)
        found = attribute(
            entries,
            event.stack,
            event.occurred_at,
            settle_window=self._settle_window,
            interval=self._interval,
            refused=self._refused,
        )
        occurrence = CrashOccurrence(
            event,
            signature_of(event, app.namespaces, app.native_libraries),
            self._facts(event, found.blamed),
            entries,
            history.truncated,
            None if found.blamed is None else found.blamed.sequence,
        )
        self._context.occurrences = (*self._context.occurrences, occurrence)
        self._bus.publish(CrashDetected(self._context.id, self._clock.utc_now(), event))
        latest = self._ledger.latest
        current = (
            event.kind.is_failure and latest is not None and event.occurred_at >= latest.started_at
        )
        return Recorded(occurrence, current, found.resume_after, found.paced)

    def record_gap(self, gap: CaptureGap) -> None:
        converted = CrashStreamGap(
            self._context.id,
            self._clock.utc_now(),
            self._offset.to_host(gap.start),
            self._offset.to_host(gap.end),
            gap.reconciled,
        )
        self._context.gaps = (*self._context.gaps, converted)
        self._bus.publish(converted)

    def _facts(self, event: CrashEvent, blamed: ExecutedCommand | None) -> CrashFacts:
        """The facts of §4.2 about the blamed command, by when the crash happened."""
        if blamed is None:
            trigger = TriggerClass.UNKNOWN
        elif isinstance(blamed.command, SendIntentCommand):
            trigger = TriggerClass.EXTERNAL_INTENT
        else:
            trigger = TriggerClass.USER_FLOW
        during_startup = in_crash_loop = False
        if (
            blamed is not None
            and event.kind.is_failure
            and isinstance(blamed.command, LaunchAppCommand)
        ):
            launch = self._ledger.of_sequence(blamed.sequence)
            if launch is not None:
                during_startup = launch.stable_at is None or launch.stable_at > event.occurred_at
                previous = self._ledger.before(launch)
                in_crash_loop = previous is not None and previous.launch_only_failure
                launch.launch_only_failure = True
        return CrashFacts(trigger, during_startup, in_crash_loop)
