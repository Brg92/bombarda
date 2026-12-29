# SPDX-License-Identifier: Apache-2.0
"""Which command a crash is blamed on, and from where the commands are sent again (ADR-0062).

The session keeps two Intents to one component apart in time, so the most recent one whose
component the stack names is the cause.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.commands import LaunchAppCommand, SendIntentCommand, StopAppCommand
from bombarda.domain.stack_trace import StackTrace


@dataclass(frozen=True)
class Attribution:
    """The command blamed for a crash and what a dying app may not have run.

    Every command with a sequence above `resume_after` is to be sent again. `paced` says that
    nothing matched the crash, so those Intents must be kept apart to find the one that did it.
    """

    blamed: ExecutedCommand | None
    resume_after: int | None
    paced: bool


def attribute(
    entries: Sequence[ExecutedCommand],
    stack: StackTrace | None,
    occurred_at: datetime,
    *,
    settle_window: timedelta,
    interval: timedelta,
    refused: Collection[int],
) -> Attribution:
    """Blame a crash on one of `entries`, the commands started at or before it, in order.

    `refused` holds the sequences of the Intents the system answered and did not deliver:
    they caused nothing. An Intent that got no answer may have arrived, and is not in it.
    """
    candidates: list[ExecutedCommand] = []  # the Intents since the latest launch, latest first
    for entry in reversed(entries):
        if isinstance(entry.command, LaunchAppCommand):
            break
        if isinstance(entry.command, SendIntentCommand) and entry.sequence not in refused:
            candidates.append(entry)

    for entry in candidates:
        if occurred_at - entry.started_at <= settle_window and _names(stack, entry):
            return Attribution(entry, entry.sequence, paced=False)

    # By time. A force stop cannot cause a crash.
    blamed = next(
        (
            entry
            for entry in reversed(entries)
            if not isinstance(entry.command, StopAppCommand) and entry.sequence not in refused
        ),
        None,
    )
    recent = [entry for entry in candidates if occurred_at - entry.started_at <= interval]
    if recent:
        return Attribution(blamed, recent[-1].sequence, paced=True)
    return Attribution(blamed, blamed.sequence if blamed else None, paced=False)


def _names(stack: StackTrace | None, entry: ExecutedCommand) -> bool:
    """Whether a frame of the stack or of a cause is in the class of the command's component."""
    command = entry.command
    if not isinstance(command, SendIntentCommand) or command.intent.component is None:
        return False
    name = command.intent.component.class_name
    trace = stack
    while trace is not None:
        if any(f.owner == name or f.owner.startswith(f"{name}$") for f in trace.frames):
            return True
        trace = trace.cause
    return False
