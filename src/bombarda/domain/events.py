# SPDX-License-Identifier: Apache-2.0
"""Domain events: immutable facts about a session.

The application layer publishes them on the event bus (ADR-0028).
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import SessionId
from bombarda.domain.session_config import SessionConfig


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


@dataclass(frozen=True)
class SessionStarted(DomainEvent):
    """The session is set up: the app is analyzed and the crash capture is open."""

    config: SessionConfig
    device: DeviceInfo
    app: AppMetadata


@dataclass(frozen=True)
class PhaseChanged(DomainEvent):
    """The session state machine entered a state. `previous` is `None` for the first one."""

    previous: SessionPhase | None
    current: SessionPhase


@dataclass(frozen=True)
class SessionTimeout(DomainEvent):
    """The active time budget is spent (ADR-0010)."""

    active_elapsed: timedelta


@dataclass(frozen=True)
class SessionEnded(DomainEvent):
    """The session is over, with the three durations of its summary (ADR-0010).

    `total_time` covers at least `setup_time` plus `active_time`.
    """

    reason: EndReason
    setup_time: timedelta
    active_time: timedelta
    total_time: timedelta

    def __post_init__(self) -> None:
        super().__post_init__()
        if self.total_time < self.setup_time + self.active_time:
            raise InvariantViolation(
                f"the total time {self.total_time} is shorter than setup {self.setup_time} "
                f"plus active {self.active_time}"
            )


def _require_utc(value: datetime) -> None:
    if value.utcoffset() != timedelta():
        raise InvariantViolation(f"a time is timezone-aware and in UTC, got {value.isoformat()}")
