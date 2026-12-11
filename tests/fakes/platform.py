# SPDX-License-Identifier: Apache-2.0
"""The fake platform that proves the core does not depend on Android (ADR-0003)."""

from bombarda.domain.ports import DeviceDriver, EmulatorLauncher, PlatformFactory
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher


class FakePlatformFactory(PlatformFactory):
    """Hands out a fake driver and a fake launcher.

    By default the driver has no device, and the launcher starts one that it does not list.
    """

    def __init__(
        self,
        driver: FakeDeviceDriver | None = None,
        launcher: FakeEmulatorLauncher | None = None,
    ) -> None:
        self.driver = FakeDeviceDriver() if driver is None else driver
        self.launcher = (
            FakeEmulatorLauncher(FakeDevice(device_info("fake-emulator")))
            if launcher is None
            else launcher
        )

    def device_driver(self) -> DeviceDriver:
        return self.driver

    def emulator_launcher(self) -> EmulatorLauncher:
        return self.launcher
