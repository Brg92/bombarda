# SPDX-License-Identifier: Apache-2.0
"""The ready devices and the third-party apps of each, to list or to pick from (ADR-0038),
and the devices that are not ready (ADR-0042, ADR-0044).
"""

from collections.abc import Sequence
from dataclasses import dataclass

from bombarda.domain.device import DeviceInfo
from bombarda.domain.diagnostics import AdbDeviceState, add_blocked_devices
from bombarda.domain.errors import PortError
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.ports import DeviceDriver, HostDiagnostics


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


@dataclass(frozen=True)
class Targets:
    """Every device there is. `error` says why those that are not ready are unknown."""

    ready: Sequence[DeviceListing]
    not_ready: Sequence[AdbDeviceState] = ()
    error: PortError | None = None


async def find_targets(driver: DeviceDriver, diagnostics: HostDiagnostics) -> Targets:
    """The ready devices as `list_targets` gives them, and the ones that cannot be used yet."""
    # The driver goes first: it starts the adb server, which `diagnostics` never does.
    ready = await list_targets(driver)
    known: Sequence[AdbDeviceState] = ()
    failure: PortError | None = None
    try:
        known = await diagnostics.adb_devices()
    except PortError as error:
        failure = error
    devices = add_blocked_devices(known, await diagnostics.usb_devices_without_access())
    return Targets(ready, tuple(device for device in devices if not device.usable), failure)
