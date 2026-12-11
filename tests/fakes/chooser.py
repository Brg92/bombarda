# SPDX-License-Identifier: Apache-2.0
"""A `TargetChooser` that answers what it was told to, and records what it was asked."""

from collections.abc import Sequence

from bombarda.application.target_selection import SelectionFailed
from bombarda.domain.device import DeviceInfo
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp


class FakeTargetChooser:
    """Without a `device` or an `app` to answer, it makes no choice of it."""

    def __init__(self, device: str | None = None, app: str | None = None) -> None:
        self._device = device
        self._app = app
        self.devices_offered: list[list[str]] = []
        self.apps_offered: list[tuple[str, list[str]]] = []

    async def choose_device(self, devices: Sequence[DeviceInfo]) -> DeviceId:
        self.devices_offered.append([device.id.value for device in devices])
        if self._device is None:
            raise SelectionFailed("no choice made")
        return DeviceId(self._device)

    async def choose_app(self, device: DeviceId, apps: Sequence[InstalledApp]) -> PackageName:
        self.apps_offered.append((device.value, [app.package.value for app in apps]))
        if self._app is None:
            raise SelectionFailed("no choice made")
        return PackageName(self._app)
