# SPDX-License-Identifier: Apache-2.0
"""What `doctor` finds on a host, and what it says about it (ADR-0039)."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum

from bombarda.domain.errors import InvariantViolation

# The one state in which a device accepts commands (ADR-0033).
_READY_STATE = "device"
# adb follows this state with an explanation and a link.
_NO_PERMISSIONS = "no permissions"
# The state Bombarda gives a device that is on USB and cannot be opened (ADR-0044).
NO_USB_ACCESS = "no USB access"
# What to do about a device that is not ready, by the name of its state (ADR-0042).
_HINTS = {
    "unauthorized": "accept the USB debugging prompt on the device",
    "offline": "reconnect it, or restart adb yourself",
    _NO_PERMISSIONS: "add a udev rule for it, see `bombarda doctor`",
    NO_USB_ACCESS: "add a udev rule for it, see `bombarda doctor`",
}
_OTHER_HINT = "check `adb devices`"


class CheckStatus(Enum):
    OK = "ok"
    WARNING = "warning"
    ERROR = "error"


@dataclass(frozen=True)
class CheckResult:
    """One line of `doctor`. A warning or an error says how to fix it."""

    name: str
    status: CheckStatus
    detail: str
    advice: str = ""

    def __post_init__(self) -> None:
        if not self.name or not self.detail:
            raise InvariantViolation("a check has a name and a detail")
        if self.status is not CheckStatus.OK and not self.advice:
            raise InvariantViolation(f"the check {self.name!r} says nothing about the fix")


@dataclass(frozen=True)
class ToolReport:
    """What looking for a program found.

    No `path` means it was not found. `problem` says why a program that was looked for cannot be
    used; `version` is what it answered.
    """

    path: str | None = None
    version: str | None = None
    problem: str = ""

    def __post_init__(self) -> None:
        if self.version is not None and (self.path is None or self.problem):
            raise InvariantViolation("only a program that was found and answers has a version")


@dataclass(frozen=True)
class JavaReport(ToolReport):
    """The Java that the Android tools would use; `major` is 8 for `1.8.0`."""

    major: int | None = None


@dataclass(frozen=True)
class RetraceReport(ToolReport):
    """R8 `retrace`. With `fallback`, it is the class in a jar and not the official launcher."""

    fallback: bool = False


@dataclass(frozen=True)
class AdbServerReport:
    """The adb server a session would use.

    `local` is whether it is on this host, and `problem` why its address cannot be used.
    """

    address: str
    answers: bool
    local: bool
    problem: str = ""


@dataclass(frozen=True)
class AdbDeviceState:
    """One device with its state, in the words of adb or `NO_USB_ACCESS`."""

    serial: str
    state: str

    @property
    def usable(self) -> bool:
        return self.state == _READY_STATE

    @property
    def state_name(self) -> str:
        """The state without the explanation adb adds to `no permissions`."""
        return _NO_PERMISSIONS if self.state.startswith(_NO_PERMISSIONS) else self.state

    @property
    def hint(self) -> str:
        """In a few words, what to do about a device that is not ready."""
        return _HINTS.get(self.state_name, _OTHER_HINT)

    @property
    def anonymous(self) -> bool:
        """Whether adb could not read the serial, which it then writes as question marks."""
        return not self.serial.strip("?")


def add_blocked_devices(
    known: Sequence[AdbDeviceState], blocked: Sequence[AdbDeviceState]
) -> tuple[AdbDeviceState, ...]:
    """The devices the server knows, then those of `blocked` it does not (ADR-0044).

    For one serial the word of the server wins. A device it cannot open and cannot name is taken
    to be one of the new ones, and gives way to it, one for one.
    """
    serials = {device.serial for device in known}
    new = [device for device in blocked if device.serial not in serials]
    replaced = len(new)
    kept: list[AdbDeviceState] = []
    for device in known:
        if replaced and device.anonymous and device.state_name == _NO_PERMISSIONS:
            replaced -= 1
        else:
            kept.append(device)
    return (*kept, *new)


@dataclass(frozen=True)
class BombardaEmulator:
    """A running emulator that Bombarda started and whose session is gone.

    `serial` is `None` while it listens on no console port yet.
    """

    pid: int
    serial: str | None
    log_directory: str
