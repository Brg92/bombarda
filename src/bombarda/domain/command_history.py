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

    `sequence` is given by the executor, one command at a time. Replay reproduces the gap
    from the `finished_at` of a command to the `started_at` of the next, since races need timing.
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


@dataclass(frozen=True)
class CommandRingBuffer:
    """The last `capacity` executed commands, oldest first.

    It is ordered by sequence alone: times are not ordered between entries, since the host
    clock can step back (ADR-0049). `dropped` counts the entries that a full buffer let go.
    """

    capacity: int
    entries: tuple[ExecutedCommand, ...] = ()
    dropped: int = 0

    def __post_init__(self) -> None:
        if self.capacity < 1:
            raise InvariantViolation(f"a history holds at least 1 command, got {self.capacity}")
        if len(self.entries) > self.capacity:
            raise InvariantViolation(
                f"a history of capacity {self.capacity} cannot hold {len(self.entries)} commands"
            )
        for earlier, later in zip(self.entries, self.entries[1:], strict=False):
            _require_after(earlier, later)
        if self.dropped < 0:
            raise InvariantViolation(
                f"a number of dropped commands cannot be negative, got {self.dropped}"
            )
        if self.dropped and not self.entries:
            raise InvariantViolation("a history that dropped commands keeps the latest one")

    @classmethod
    def empty(cls, capacity: int) -> "CommandRingBuffer":
        """Return the history of a session that has executed nothing yet."""
        return cls(capacity)

    @property
    def truncated(self) -> bool:
        """Whether older commands were dropped, so that the history may be partial (I-8)."""
        return self.dropped > 0

    def append(self, entry: ExecutedCommand) -> "CommandRingBuffer":
        """Return this history with `entry` added, without the oldest command if it was full.

        Raise InvariantViolation if `entry` does not come after the latest command.
        """
        if self.entries:
            _require_after(self.entries[-1], entry)
        entries = (*self.entries, entry)
        overflow = len(entries) - self.capacity
        if overflow <= 0:
            return CommandRingBuffer(self.capacity, entries, self.dropped)
        return CommandRingBuffer(self.capacity, entries[overflow:], self.dropped + overflow)

    def until(self, instant: datetime) -> tuple[ExecutedCommand, ...]:
        """Return the commands started at or before `instant`, in order.

        A crash takes this rather than the whole history, since it can be detected late.
        """
        require_utc(instant)
        return tuple(entry for entry in self.entries if entry.started_at <= instant)


def _require_after(earlier: ExecutedCommand, later: ExecutedCommand) -> None:
    if later.sequence <= earlier.sequence:
        raise InvariantViolation(
            f"a command sequence increases in a history, got {later.sequence} "
            f"after {earlier.sequence}"
        )
