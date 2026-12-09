# SPDX-License-Identifier: Apache-2.0
"""What kind of failure was observed and how bad it is."""

from enum import Enum, IntEnum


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
