# SPDX-License-Identifier: Apache-2.0
"""Which device a session runs on, and whether Bombarda started it (ADR-0035)."""

import contextlib
import logging
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass

from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import DeviceId
from bombarda.domain.ports import DeviceDriver, EmulatorLauncher

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SessionDevice:
    id: DeviceId
    owned: bool  # Bombarda started it, and stops it when the session ends


def choose_device(devices: Sequence[DeviceInfo], requested: DeviceId | None) -> DeviceId | None:
    """The connected device to use, or `None` when an emulator has to be started.

    A requested device that is not connected is an error and never a reason to start one. With
    none requested, several devices are an error too: a session targets one the user can tell
    (ADR-0012, ADR-0038).
    """
    if requested is None:
        if len(devices) > 1:
            serials = ", ".join(device.id.value for device in devices)
            raise DeviceUnavailable(
                f"several devices are ready ({serials}): pass --device with one of them"
            )
        return devices[0].id if devices else None
    if any(device.id == requested for device in devices):
        return requested
    raise DeviceUnavailable(f"device {requested.value} is not connected or not ready")


@contextlib.asynccontextmanager
async def session_device(
    driver: DeviceDriver, launcher: EmulatorLauncher, requested: DeviceId | None = None
) -> AsyncGenerator[SessionDevice, None]:
    """Hold the device of a session; an emulator started for it is stopped on the way out."""
    chosen = choose_device(await driver.list_devices(), requested)
    if chosen is not None:
        yield SessionDevice(chosen, owned=False)
        return
    _logger.info("no device is ready: starting an emulator")
    emulator = await launcher.start()
    try:
        yield SessionDevice(emulator.device, owned=True)
    finally:
        await emulator.stop()
