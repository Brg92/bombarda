# SPDX-License-Identifier: Apache-2.0
"""The device a session runs on."""

from dataclasses import dataclass
from enum import Enum

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import DeviceId


class DeviceKind(Enum):
    PHYSICAL = "physical"
    VIRTUAL = "virtual"


class DeviceLink(Enum):
    """How the host reaches the device."""

    USB = "usb"
    NETWORK = "network"  # network chaos would cut the control channel (R-03, S-05)
    LOCAL = "local"  # emulator on the host


@dataclass(frozen=True)
class DeviceInfo:
    """What is known about a connected device. `abis` drives split selection (ADR-0009)."""

    id: DeviceId
    kind: DeviceKind
    link: DeviceLink
    model: str
    os_api_level: int
    rooted: bool
    abis: tuple[str, ...]

    def __post_init__(self) -> None:
        if self.os_api_level < 1:
            raise InvariantViolation(f"an API level is at least 1, got {self.os_api_level}")
