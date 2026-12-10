# SPDX-License-Identifier: Apache-2.0
"""The `DeviceDriver` of Android (spec §7).

Detection rules and the adb server: ADR-0033. Third-party apps: ADR-0037.
"""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_result import CommandResult
from bombarda.domain.commands import ActionCommand
from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import DeviceUnavailable, InvariantViolation
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.ports import DeviceDriver
from bombarda.domain.secret import Placeholder, Secret
from bombarda.infrastructure.platforms.android.detection import (
    device_info,
    is_rooted,
    parse_getprop,
)
from bombarda.infrastructure.platforms.android.packages import (
    parse_package_list,
    parse_package_versions,
)
from bombarda.infrastructure.platforms.android.server import AdbServer, ensure_server
from bombarda.infrastructure.platforms.android.transport.adb import ListedDevice

_logger = logging.getLogger(__name__)

# The one state in which a device accepts commands.
_READY = "device"


class Transport(AdbServer, Protocol):
    """The blocking calls the driver needs. `AdbTransport` makes them."""

    def list_devices(self) -> Sequence[ListedDevice]: ...

    def getprop(self, serial: str) -> str: ...

    def root_probe(self, serial: str) -> str: ...

    def third_party_packages(self, serial: str) -> str: ...

    def package_versions(self, serial: str) -> str: ...


class AndroidDriver(DeviceDriver):
    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    async def list_devices(self) -> Sequence[DeviceInfo]:
        await self._ensure_server()
        devices: list[DeviceInfo] = []
        for listed in await asyncio.to_thread(self._transport.list_devices):
            if listed.state != _READY:
                # Said out loud: an emulator may be started while this device waits (ADR-0035).
                _logger.warning("not using device %s: it is %s", listed.serial, listed.state)
                continue
            device = await self._describe(listed.serial)
            if device is not None:
                devices.append(device)
        return devices

    async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]:
        await self._ensure_server()
        listed = await asyncio.to_thread(self._transport.third_party_packages, device.value)
        packages = parse_package_list(listed)
        dumped = await asyncio.to_thread(self._transport.package_versions, device.value)
        versions = parse_package_versions(dumped)
        if packages and versions.keys().isdisjoint(packages):
            _logger.warning(
                "device %s: the package dump has no entry for any listed app (%d), "
                "so no version is known",
                device.value,
                len(packages),
            )
        return [
            InstalledApp(package, *versions.get(package, (None, None)))
            for package in sorted(packages, key=lambda package: package.value)
        ]

    async def install(self, device: DeviceId, artifact: AppArtifact) -> PackageName:
        raise NotImplementedError("M2-6")

    async def fetch_artifact(
        self, device: DeviceId, app: PackageName, destination: Path
    ) -> AppArtifact:
        raise NotImplementedError("M2-6")

    async def execute(
        self,
        device: DeviceId,
        app: PackageName,
        command: ActionCommand,
        secrets: Mapping[Placeholder, Secret],
    ) -> CommandResult:
        raise NotImplementedError("M3")

    async def is_running(self, device: DeviceId, app: PackageName) -> bool:
        raise NotImplementedError("M3")

    async def _ensure_server(self) -> None:
        await ensure_server(self._transport)

    async def _describe(self, serial: str) -> DeviceInfo | None:
        """Read one device; `None` when it vanished or its answers are unusable."""
        try:
            properties = await asyncio.to_thread(self._transport.getprop, serial)
            probe = await asyncio.to_thread(self._transport.root_probe, serial)
            return device_info(serial, parse_getprop(properties), is_rooted(probe))
        except DeviceUnavailable:
            return None
        except InvariantViolation as error:
            _logger.warning("skipping device %s: %s", serial, error)
            return None
