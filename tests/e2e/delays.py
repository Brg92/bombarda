# SPDX-License-Identifier: Apache-2.0
"""How long after its intent each crash of a session came, as a device run reports it (ADR-0063)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from bombarda.domain.commands import LaunchAppCommand, SendIntentCommand
from bombarda.domain.crash import CrashEvent
from bombarda.domain.crash_group import CrashOccurrence
from bombarda.domain.intent import IntentSpec


@dataclass(frozen=True)
class Delays:
    """The failures whose stack names the component of the blamed intent, and the others.

    `preceding` counts the others that came at most the interval before an intent to a component
    their stack names: a sign that their time was converted too early.
    """

    smallest: timedelta | None
    largest: timedelta | None
    matched: int
    unmatched: int
    preceding: int

    def __str__(self) -> str:
        span = "none"
        if self.smallest is not None and self.largest is not None:
            span = f"{_milliseconds(self.smallest)} to {_milliseconds(self.largest)} ms"
        return (
            f"intent to crash: {span} over {self.matched} failures; "
            f"{self.unmatched} not matched by component, {self.preceding} preceding their intent"
        )


def crash_delays(
    occurrences: Sequence[CrashOccurrence],
    sent: Sequence[tuple[datetime, IntentSpec]],
    interval: timedelta,
) -> Delays:
    """Measure the failures of a session against the intents it sent, with when each started."""
    delays: list[timedelta] = []
    unmatched = preceding = 0
    for occurrence in occurrences:
        event = occurrence.event
        if not event.kind.is_failure:
            continue
        blamed = next(
            (e for e in occurrence.history if e.sequence == occurrence.blamed),
            None,
        )
        if (
            blamed is not None
            and isinstance(blamed.command, SendIntentCommand)
            and _names(event, blamed.command.intent)
        ):
            delays.append(event.occurred_at - blamed.started_at)
            continue
        unmatched += 1
        preceding += any(
            timedelta() < started - event.occurred_at <= interval and _names(event, intent)
            for started, intent in sent
        )
    return Delays(
        min(delays, default=None), max(delays, default=None), len(delays), unmatched, preceding
    )


def launch_blamed(
    occurrences: Sequence[CrashOccurrence], sent: Sequence[tuple[datetime, IntentSpec]]
) -> list[str]:
    """One line for each failure blamed on a launch, with the intent sent next after that launch.

    A negative gap says that the converted time of the crash is before that intent: the sign
    that the crash was the intent's and its time was converted too early.
    """
    lines: list[str] = []
    for occurrence in occurrences:
        event = occurrence.event
        blamed = next((e for e in occurrence.history if e.sequence == occurrence.blamed), None)
        if not event.kind.is_failure or blamed is None:
            continue
        if not isinstance(blamed.command, LaunchAppCommand):
            continue
        following = next((start for start, _ in sent if start > blamed.started_at), None)
        gap = "no intent after that launch"
        if following is not None:
            gap = (
                f"next intent started {following.isoformat()}, "
                f"crash minus intent {_milliseconds(event.occurred_at - following)} ms"
            )
        lines.append(
            f"blamed on a launch: {event.error_type} at {event.occurred_at.isoformat()}; {gap}"
        )
    return lines


def _names(event: CrashEvent, intent: IntentSpec) -> bool:
    """Whether a frame of the crash or of a cause is in the class of the intent's component."""
    if intent.component is None:
        return False
    name = intent.component.class_name
    trace = event.stack
    while trace is not None:
        if any(f.owner == name or f.owner.startswith(f"{name}$") for f in trace.frames):
            return True
        trace = trace.cause
    return False


def _milliseconds(delay: timedelta) -> int:
    return round(delay / timedelta(milliseconds=1))
