# SPDX-License-Identifier: Apache-2.0
"""Which device a session runs on, and whether Bombarda started it (ADR-0035, ADR-0043)."""

import contextlib
import logging
from collections.abc import AsyncGenerator, Sequence
from dataclasses import dataclass

from bombarda.application.target_selection import TargetChooser
from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import DeviceId
from bombarda.domain.ports import DeviceDriver, EmulatorLauncher

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class SessionDevice:
    info: DeviceInfo
    owned: bool  # Bombarda started it, and stops it when the session ends

    @property
    def id(self) -> DeviceId:
        return self.info.id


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


def _listed(devices: Sequence[DeviceInfo], wanted: DeviceId) -> DeviceInfo:
    for device in devices:
        if device.id == wanted:
            return device
    raise DeviceUnavailable(f"device {wanted.value} is not connected or not ready")


@contextlib.asynccontextmanager
async def session_device(
    driver: DeviceDriver,
    launcher: EmulatorLauncher,
    requested: DeviceId | None = None,
    chooser: TargetChooser | None = None,
) -> AsyncGenerator[SessionDevice, None]:
    """Hold the device of a session; an emulator started for it is stopped on the way out.

    With a `chooser`, it picks among several ready devices when none is requested.
    Raise `DeviceUnavailable` also when an emulator that was started is not listed.
    """
    devices = await driver.list_devices()
    if requested is None and chooser is not None and len(devices) > 1:
        chosen = await chooser.choose_device(devices)
    else:
        chosen = choose_device(devices, requested)
    if chosen is not None:
        yield SessionDevice(_listed(devices, chosen), owned=False)
        return
    _logger.info("no device is ready: starting an emulator")
    emulator = await launcher.start()
    try:
        # The launcher gives an id only: the device is listed again to know what it is.
        started = _listed(await driver.list_devices(), emulator.device)
        yield SessionDevice(started, owned=True)
    finally:
        await emulator.stop()
