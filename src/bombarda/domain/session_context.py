# SPDX-License-Identifier: Apache-2.0
"""The state of one session."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta

from bombarda.domain._durations import require_not_negative
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.command_history import CommandRingBuffer
from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import SessionId
from bombarda.domain.secret import Placeholder, Secret
from bombarda.domain.session_config import SessionConfig


@dataclass
class SessionContext:
    """All the state of one session, injected where it is needed (ADR-0012).

    It is the one mutable aggregate of the domain: it holds immutable values and is changed
    only from the event loop. It grows with the slices (ADR-0029): the crash groups arrive in
    M3, the navigation graph and the current screen in M4.

    `history` holds the executed commands; each append replaces it (ADR-0049). Its capacity is
    `config.history_size`, checked when the context is built.

    `app` is known after `BOOTSTRAP`. `active_elapsed` is the active time spent so far.
    It is checked when the context is built; whoever updates it keeps it non-negative (ADR-0030).
    """

    id: SessionId
    config: SessionConfig
    device: DeviceInfo
    secrets: Mapping[Placeholder, Secret]
    history: CommandRingBuffer
    app: AppMetadata | None = None
    active_elapsed: timedelta = timedelta()

    def __post_init__(self) -> None:
        require_not_negative(self.active_elapsed)
        if self.history.capacity != self.config.history_size:
            raise InvariantViolation(
                f"the history holds {self.history.capacity} commands, "
                f"but the configuration asks for {self.config.history_size}"
            )
