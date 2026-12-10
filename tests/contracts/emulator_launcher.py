# SPDX-License-Identifier: Apache-2.0
"""The contract of `EmulatorLauncher` and of the `RunningEmulator` it returns."""

from abc import ABC, abstractmethod

import pytest

from bombarda.domain.device import DeviceKind, DeviceLink
from bombarda.domain.ports import DeviceDriver, EmulatorLauncher


class EmulatorLauncherHarness(ABC):
    """A launcher, and a driver that sees the devices it starts."""

    launcher: EmulatorLauncher
    driver: DeviceDriver


@pytest.mark.asyncio
class EmulatorLauncherContract(ABC):
    @pytest.fixture
    @abstractmethod
    def harness(self) -> EmulatorLauncherHarness: ...

    async def test_the_started_emulator_is_listed_as_a_local_virtual_device(
        self, harness: EmulatorLauncherHarness
    ) -> None:
        emulator = await harness.launcher.start()
        try:
            [device] = [
                device
                for device in await harness.driver.list_devices()
                if device.id == emulator.device
            ]
        finally:
            await emulator.stop()

        assert device.kind is DeviceKind.VIRTUAL
        assert device.link is DeviceLink.LOCAL

    async def test_a_stopped_emulator_is_no_longer_listed(
        self, harness: EmulatorLauncherHarness
    ) -> None:
        emulator = await harness.launcher.start()

        await emulator.stop()

        assert emulator.device not in [d.id for d in await harness.driver.list_devices()]

    async def test_stopping_twice_is_safe(self, harness: EmulatorLauncherHarness) -> None:
        emulator = await harness.launcher.start()

        await emulator.stop()
        await emulator.stop()

        assert emulator.device not in [d.id for d in await harness.driver.list_devices()]
