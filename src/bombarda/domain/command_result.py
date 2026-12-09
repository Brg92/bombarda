# SPDX-License-Identifier: Apache-2.0
"""How the execution of a command went."""

from dataclasses import dataclass
from enum import Enum


class CommandStatus(Enum):
    DONE = "done"
    FAILED = "failed"


@dataclass(frozen=True)
class CommandResult:
    """The outcome a device driver reports. `detail` is already masked (ADR-0021)."""

    status: CommandStatus
    detail: str | None = None
