# SPDX-License-Identifier: Apache-2.0
"""The `DeviceDriver` of Android (spec §7). Detection rules and the adb server: ADR-0033."""

import asyncio
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Protocol

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_result import CommandResult
from bombarda.domain.commands import ActionCommand
from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import DeviceUnavailable, InvariantViolation, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import DeviceDriver
from bombarda.domain.secret import Placeholder, Secret
from bombarda.infrastructure.platforms.android.detection import (
    device_info,
    is_loopback,
    is_rooted,
    parse_getprop,
)
from bombarda.infrastructure.platforms.android.transport.adb import ListedDevice

_logger = logging.getLogger(__name__)

# The one state in which a device accepts commands.
_READY = "device"


class Transport(Protocol):
    """The blocking calls the driver needs. `AdbTransport` makes them."""

    @property
    def server_host(self) -> str: ...

    @property
    def server_port(self) -> int: ...

    def server_answers(self) -> bool: ...

    def system_adb(self) -> str | None: ...

    def start_server(self, adb: str) -> None: ...

    def list_devices(self) -> Sequence[ListedDevice]: ...

    def getprop(self, serial: str) -> str: ...

    def root_probe(self, serial: str) -> str: ...


class AndroidDriver(DeviceDriver):
    def __init__(self, transport: Transport) -> None:
        self._transport = transport

    async def list_devices(self) -> Sequence[DeviceInfo]:
        await self._ensure_server()
        devices: list[DeviceInfo] = []
        for listed in await asyncio.to_thread(self._transport.list_devices):
            if listed.state != _READY:
                continue
            device = await self._describe(listed.serial)
            if device is not None:
                devices.append(device)
        return devices

    async def list_apps(self, device: DeviceId) -> Sequence[PackageName]:
        raise NotImplementedError("M2-2")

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
        """Make sure the adb server answers, starting it only with the `adb` of the system."""
        if await asyncio.to_thread(self._transport.server_answers):
            return
        host, port = self._transport.server_host, self._transport.server_port
        failure = f"no adb server answers at {host}:{port}"
        advice = "install the Android platform-tools or run `bombarda doctor`"
        adb = None
        if is_loopback(host):
            adb = await asyncio.to_thread(self._transport.system_adb)
        if adb is None:
            raise PortError(f"{failure}: {advice}")
        try:
            await asyncio.to_thread(self._transport.start_server, adb)
        except PortError as error:
            raise PortError(f"{failure}: {advice} ({error})") from error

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
