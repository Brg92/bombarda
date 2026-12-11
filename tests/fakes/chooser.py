# SPDX-License-Identifier: Apache-2.0
"""A `TargetChooser` that answers what it was told to, and records what it was asked."""

from collections.abc import Sequence

from bombarda.application.target_selection import SelectionFailed
from bombarda.domain.device import DeviceInfo
from bombarda.domain.identity import DeviceId


class FakeTargetChooser:
    """Without a `device` to answer, it makes no choice."""

    def __init__(self, device: str | None = None) -> None:
        self._device = device
        self.devices_offered: list[list[str]] = []

    async def choose_device(self, devices: Sequence[DeviceInfo]) -> DeviceId:
        self.devices_offered.append([device.id.value for device in devices])
        if self._device is None:
            raise SelectionFailed("no choice made")
        return DeviceId(self._device)
