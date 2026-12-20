# SPDX-License-Identifier: Apache-2.0
"""The result of a session and the exit code it asks for (state machine §5.7, ADR-0024)."""

from dataclasses import dataclass
from datetime import timedelta

from bombarda.application.session.vectors import VectorCoverage
from bombarda.domain.events import EndReason
from bombarda.domain.session_config import ChaosVector


@dataclass(frozen=True)
class SessionOutcome:
    """What the summary and the exit code need that the context does not hold.

    `executed_commands` counts the commands that a vector issued in `STRESSING`, as ADR-0026
    defines them. `allowance_used_up` says that recovery used up its allowance. The clock offset
    is how far the device clock was ahead of the host's, and `clock_uncertainty` is `None` when
    it could not be measured. `error` is the one-line, masked reason of an `ERROR` end.
    `refused_intents` counts the intents whose result was `FAILED` (the system refused them, so
    they are no failed command, ADR-0056), and `refused_service_intents` the ones among them
    that addressed a service.
    """

    reason: EndReason
    setup_time: timedelta
    active_time: timedelta
    total_time: timedelta
    executed_commands: int
    has_findings: bool
    allowance_used_up: bool
    coverage: tuple[VectorCoverage, ...] = ()
    unavailable_vectors: tuple[ChaosVector, ...] = ()
    disabled_vectors: tuple[str, ...] = ()
    clock_offset: timedelta = timedelta()
    clock_uncertainty: timedelta | None = None
    error: str | None = None
    refused_intents: int = 0
    refused_service_intents: int = 0


def exit_code(outcome: SessionOutcome) -> int:
    """The exit code of a session: `2` for an error, `1` for findings, `3` when inconclusive.

    The order is error, findings, inconclusive, `0` (a signal comes first, but the CLI adds
    `128 + n` itself: an interrupted session gives the code of what it found).
    An `EXHAUSTED` session is a completed run unless it executed no command (ADR-0026), a
    `CRASH_LOOP` with no crash or ANR is inconclusive, and so is a `TIMEOUT` that used up the
    recovery allowance or an interrupted session that found nothing.
    """
    if outcome.reason is EndReason.ERROR:
        return 2
    if outcome.has_findings:
        return 1
    if _inconclusive(outcome):
        return 3
    return 0


def _inconclusive(outcome: SessionOutcome) -> bool:
    match outcome.reason:
        case EndReason.EXHAUSTED:
            return outcome.executed_commands == 0
        case EndReason.TIMEOUT:
            return outcome.allowance_used_up
        case EndReason.CRASH_LOOP | EndReason.INTERRUPTED:
            return True
        case EndReason.ERROR:
            return False
