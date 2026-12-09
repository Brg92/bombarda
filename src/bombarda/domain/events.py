# SPDX-License-Identifier: Apache-2.0
"""Domain events: immutable facts about a session.

The application layer publishes them on the event bus (ADR-0028).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import SessionId


class RestartReason(Enum):
    """Why the app under test was restarted."""

    AFTER_CRASH = "after_crash"
    AFTER_HANG = "after_hang"
    LEFT_APP = "left_app"
    PLANNED = "planned"  # requested by a chaos vector, or the final cold start of a session


class SessionPhase(Enum):
    """The states of the session state machine (docs/07-state-machine.md), not screens."""

    BOOTSTRAP = "bootstrap"
    INFILTRATING = "infiltrating"
    EXPLORING = "exploring"
    STRESSING = "stressing"
    RECOVERING = "recovering"
    TEARDOWN = "teardown"


class EndReason(Enum):
    """Why a session ended."""

    TIMEOUT = "timeout"
    EXHAUSTED = "exhausted"  # nothing left to try
    CRASH_LOOP = "crash_loop"  # the app can no longer be restarted
    INTERRUPTED = "interrupted"  # Ctrl-C, SIGTERM or SIGHUP
    ERROR = "error"


@dataclass(frozen=True)
class DomainEvent:
    """Base type of every event: the session it belongs to and when it happened."""

    session: SessionId
    at: datetime

    def __post_init__(self) -> None:
        _require_utc(self.at)


def _require_utc(value: datetime) -> None:
    if value.utcoffset() != timedelta():
        raise InvariantViolation(f"a time is timezone-aware and in UTC, got {value.isoformat()}")
