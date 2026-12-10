# SPDX-License-Identifier: Apache-2.0
"""The `PlatformFactory` of Android (spec §7).

This module imports neither the driver nor the transport. Importing `adbutils` reads
`ANDROID_ADB_SERVER_PORT` and fails on a value that is not a number, which must not stop a command
that needs no device (ADR-0036).
"""

from bombarda.domain.errors import PortError
from bombarda.domain.ports import DeviceDriver, PlatformFactory


class AndroidPlatformFactory(PlatformFactory):
    def __init__(self) -> None:
        self._driver: DeviceDriver | None = None

    def device_driver(self) -> DeviceDriver:
        if self._driver is None:
            try:
                from bombarda.infrastructure.platforms.android.driver import AndroidDriver
                from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
            except ValueError as error:
                raise PortError(
                    f"adbutils cannot be loaded, check ANDROID_ADB_SERVER_PORT: {error}"
                ) from error
            self._driver = AndroidDriver(AdbTransport())
        return self._driver
