# SPDX-License-Identifier: Apache-2.0
"""The ready devices and the third-party apps of each, to list or to pick from (ADR-0038)."""

from collections.abc import Sequence
from dataclasses import dataclass

from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import PortError
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.ports import DeviceDriver


@dataclass(frozen=True)
class DeviceListing:
    """One device with its apps, or with the reason they could not be read."""

    device: DeviceInfo
    apps: Sequence[InstalledApp] = ()
    error: PortError | None = None


async def list_targets(driver: DeviceDriver) -> Sequence[DeviceListing]:
    """List every ready device; one whose apps cannot be read does not hide the others."""
    listings: list[DeviceListing] = []
    for device in await driver.list_devices():
        try:
            apps = await driver.list_apps(device.id)
        except PortError as error:
            listings.append(DeviceListing(device, error=error))
        else:
            listings.append(DeviceListing(device, apps=tuple(apps)))
    return listings
