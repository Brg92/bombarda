# SPDX-License-Identifier: Apache-2.0
"""The limits of a session that tests and later tuning can change (state machine §7.4)."""

from dataclasses import dataclass
from datetime import timedelta

from bombarda.domain.errors import InvariantViolation


@dataclass(frozen=True)
class SessionParameters:
    """Seconds are of the session clock.

    `recovery_allowance` is the time of recovery that does not count toward the active
    duration (ADR-0024); `None` means as much as the duration itself.
    """

    settle_window: float = 5.0
    crash_loop_threshold: int = 2
    recovery_limit: int = 3
    recovery_allowance: timedelta | None = None
    failed_command_limit: int = 5
    drain: float = 2.0
    step_timeout: float = 10.0
    intent_interval: float = 1.0  # between two Intents to one component (ADR-0062)

    def __post_init__(self) -> None:
        for name in ("settle_window", "drain", "step_timeout", "intent_interval"):
            if getattr(self, name) < 0:
                raise InvariantViolation(f"{name} cannot be negative, got {getattr(self, name)}")
        for name in ("crash_loop_threshold", "recovery_limit", "failed_command_limit"):
            if getattr(self, name) < 1:
                raise InvariantViolation(f"{name} is at least 1, got {getattr(self, name)}")
        if self.recovery_allowance is not None and self.recovery_allowance < timedelta():
            raise InvariantViolation("the recovery allowance cannot be negative")
