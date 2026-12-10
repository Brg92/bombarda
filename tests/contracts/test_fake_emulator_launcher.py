# SPDX-License-Identifier: Apache-2.0
"""The fake launcher honors the contract of `EmulatorLauncher`."""

import pytest

from tests.contracts.emulator_launcher import EmulatorLauncherContract, EmulatorLauncherHarness
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher


class FakeEmulatorLauncherHarness(EmulatorLauncherHarness):
    def __init__(self) -> None:
        emulator = FakeDevice(device_info("emulator-5554"))
        self.launcher = FakeEmulatorLauncher(emulator)
        self.driver = FakeDeviceDriver(emulator)


class TestFakeEmulatorLauncher(EmulatorLauncherContract):
    @pytest.fixture
    def harness(self) -> EmulatorLauncherHarness:
        return FakeEmulatorLauncherHarness()
