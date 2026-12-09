# SPDX-License-Identifier: Apache-2.0
"""Crashes: what kind of failure was observed, how bad it is and what the sentinel saw."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum, IntEnum

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.stack_trace import StackTrace


class CrashKind(Enum):
    JAVA = "java"  # fatal Java or Kotlin exception
    NATIVE = "native"  # fatal signal
    ANR = "anr"
    NON_FATAL = "non_fatal"  # logged exception, process survives
    STRICT_MODE = "strict_mode"

    @property
    def is_failure(self) -> bool:
        """Whether this kind counts as a failure for the `--ci` exit code (ADR-0020)."""
        return self in (CrashKind.JAVA, CrashKind.NATIVE, CrashKind.ANR)


class Severity(IntEnum):
    """Severity of a crash (ADR-0015), ordered so that `max()` picks the worst."""

    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


class CrashSource(Enum):
    """Where a crash was read from (S-01, S-03)."""

    LOG_STREAM = "log_stream"  # the report of the crash itself was read in the log stream: evidence
    SYSTEM_EVENT = "system_event"  # known only from what the system registered: the count


@dataclass(frozen=True)
class CrashEvent:
    """What the sentinel observed, with no interpretation.

    `id` is unique within a session. `process` may differ from the package, for secondary
    processes. `pid` is `None` when the source gives only the PID of the system server.
    `error_type` is an exception class, a signal, an ANR reason category or a violation name,
    and never carries dynamic values. A Java crash read from the log stream has a stack; one
    known only from a system record may not, and the log line of an ANR carries none.
    `raw_report` is an excerpt kept for forensics, already masked.
    """

    id: str
    kind: CrashKind
    package: PackageName
    process: str
    pid: int | None
    occurred_at: datetime
    error_type: str
    source: CrashSource
    stack: StackTrace | None
    raw_report: str

    def __post_init__(self) -> None:
        if not self.id:
            raise InvariantViolation("a crash needs an id")
        if not self.error_type:
            raise InvariantViolation("a crash needs an error type")
        if self.pid is not None and self.pid <= 0:
            raise InvariantViolation(f"a pid is positive, got {self.pid}")
        if self.occurred_at.utcoffset() != timedelta():
            raise InvariantViolation(
                f"a time is timezone-aware and in UTC, got {self.occurred_at.isoformat()}"
            )
        if (
            self.kind is CrashKind.JAVA
            and self.source is CrashSource.LOG_STREAM
            and self.stack is None
        ):
            raise InvariantViolation("a Java crash read from the log stream has a stack")
