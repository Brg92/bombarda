# SPDX-License-Identifier: Apache-2.0
"""The fake platform that proves the core does not depend on Android (ADR-0003)."""

from bombarda.domain.ports import DeviceDriver, PlatformFactory
from tests.fakes.device_driver import FakeDeviceDriver


class FakePlatformFactory(PlatformFactory):
    """Hands out a fake driver, over the devices given to it."""

    def __init__(self, driver: FakeDeviceDriver | None = None) -> None:
        self.driver = FakeDeviceDriver() if driver is None else driver

    def device_driver(self) -> DeviceDriver:
        return self.driver
