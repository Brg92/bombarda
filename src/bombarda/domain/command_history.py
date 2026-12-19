# SPDX-License-Identifier: Apache-2.0
"""The history of the commands a session executed, for replay (ADR-0011, ADR-0049)."""

from dataclasses import dataclass
from datetime import datetime

from bombarda.domain._time import require_utc
from bombarda.domain.command_result import CommandResult
from bombarda.domain.commands import ActionCommand
from bombarda.domain.errors import InvariantViolation


@dataclass(frozen=True)
class ExecutedCommand:
    """A command the executor ran, when it ran and how it went.

    `sequence` is given by the executor, one command at a time. Replay reproduces the gaps
    between `started_at` and `finished_at` of consecutive commands, since races need timing.
    The screen the command ran on (`state_before`) arrives in M4 (ADR-0049).
    """

    sequence: int
    command: ActionCommand
    started_at: datetime
    finished_at: datetime
    result: CommandResult

    def __post_init__(self) -> None:
        if self.sequence < 0:
            raise InvariantViolation(f"a command sequence cannot be negative, got {self.sequence}")
        require_utc(self.started_at)
        require_utc(self.finished_at)
        if self.finished_at < self.started_at:
            raise InvariantViolation(
                f"a command cannot finish before it starts, got {self.started_at.isoformat()} "
                f"to {self.finished_at.isoformat()}"
            )
