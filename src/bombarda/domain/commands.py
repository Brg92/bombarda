# SPDX-License-Identifier: Apache-2.0
"""Every action on the device, as plain data (ADR-0011).

A command has no behavior: the device driver interprets it. `kind` is the stable tag it is
serialized with, so it does not change once reports hold it.

Some commands kill the process on purpose (stop, kill, clear data and, on Android, permission
revocation). They must not be reported as crashes.
"""

from dataclasses import dataclass
from datetime import timedelta
from enum import Enum
from typing import ClassVar

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.geometry import Coordinates
from bombarda.domain.intent import IntentSpec
from bombarda.domain.secret import TextTemplate
from bombarda.domain.ui_tree import NodeSelector


class Orientation(Enum):
    PORTRAIT = "portrait"
    LANDSCAPE = "landscape"


class NetworkState(Enum):
    ONLINE = "online"
    OFFLINE = "offline"


@dataclass(frozen=True)
class ActionCommand:
    """Base class of the commands. Abstract: only its subclasses can be created."""

    kind: ClassVar[str]

    def __post_init__(self) -> None:
        if type(self) is ActionCommand:
            raise TypeError("ActionCommand is abstract")


# --- input


@dataclass(frozen=True)
class TapCommand(ActionCommand):
    kind: ClassVar[str] = "tap"

    point: Coordinates
    target: NodeSelector | None = None


@dataclass(frozen=True)
class TapBurstCommand(ActionCommand):
    """The same tap several times in quick succession, to provoke races."""

    kind: ClassVar[str] = "tap_burst"

    point: Coordinates
    count: int
    interval: timedelta
    target: NodeSelector | None = None

    def __post_init__(self) -> None:
        if self.count < 2:
            raise InvariantViolation(f"a burst has at least 2 taps, got {self.count}")
        if self.interval < timedelta():
            raise InvariantViolation(f"an interval cannot be negative, got {self.interval}")


@dataclass(frozen=True)
class LongPressCommand(ActionCommand):
    kind: ClassVar[str] = "long_press"

    point: Coordinates
    duration: timedelta

    def __post_init__(self) -> None:
        _require_positive(self.duration)


@dataclass(frozen=True)
class SwipeCommand(ActionCommand):
    kind: ClassVar[str] = "swipe"

    start: Coordinates
    end: Coordinates
    duration: timedelta

    def __post_init__(self) -> None:
        if self.end == self.start:
            raise InvariantViolation("a swipe ends where it does not start")
        _require_positive(self.duration)


@dataclass(frozen=True)
class InputTextCommand(ActionCommand):
    """Type into `target`, or into the focused field. Secrets appear only as placeholders."""

    kind: ClassVar[str] = "input_text"

    text: TextTemplate
    target: NodeSelector | None = None


@dataclass(frozen=True)
class BackCommand(ActionCommand):
    kind: ClassVar[str] = "back"


# --- environment


@dataclass(frozen=True)
class SendIntentCommand(ActionCommand):
    kind: ClassVar[str] = "send_intent"

    intent: IntentSpec


@dataclass(frozen=True)
class RotateCommand(ActionCommand):
    kind: ClassVar[str] = "rotate"

    orientation: Orientation


@dataclass(frozen=True)
class SetNetworkCommand(ActionCommand):
    kind: ClassVar[str] = "set_network"

    state: NetworkState


@dataclass(frozen=True)
class RevokePermissionCommand(ActionCommand):
    kind: ClassVar[str] = "revoke_permission"

    permission: str

    def __post_init__(self) -> None:
        _require_permission(self.permission)


@dataclass(frozen=True)
class GrantPermissionCommand(ActionCommand):
    """Give a permission back, to restore the state of the device in teardown."""

    kind: ClassVar[str] = "grant_permission"

    permission: str

    def __post_init__(self) -> None:
        _require_permission(self.permission)


# --- lifecycle


@dataclass(frozen=True)
class LaunchAppCommand(ActionCommand):
    """Start the app. Always issued right after a `StopAppCommand` (state machine §2.2)."""

    kind: ClassVar[str] = "launch_app"


@dataclass(frozen=True)
class StopAppCommand(ActionCommand):
    """Force stop.

    After repeated crashes the system keeps the dead process behind its error dialog and
    swallows a plain start (S-01).
    """

    kind: ClassVar[str] = "stop_app"


@dataclass(frozen=True)
class BackgroundAppCommand(ActionCommand):
    kind: ClassVar[str] = "background_app"


@dataclass(frozen=True)
class ForegroundAppCommand(ActionCommand):
    kind: ClassVar[str] = "foreground_app"


@dataclass(frozen=True)
class KillProcessCommand(ActionCommand):
    """Kill the process as the system would, keeping the task."""

    kind: ClassVar[str] = "kill_process"


@dataclass(frozen=True)
class ClearAppDataCommand(ActionCommand):
    kind: ClassVar[str] = "clear_app_data"


def _require_positive(duration: timedelta) -> None:
    if duration <= timedelta():
        raise InvariantViolation(f"a duration must be positive, got {duration}")


def _require_permission(permission: str) -> None:
    if not permission:
        raise InvariantViolation("a permission name cannot be empty")
