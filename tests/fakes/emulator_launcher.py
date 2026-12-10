# SPDX-License-Identifier: Apache-2.0
"""An `EmulatorLauncher` that connects a fake device."""

from bombarda.domain.errors import PortError
from bombarda.domain.identity import DeviceId
from bombarda.domain.ports import EmulatorLauncher, RunningEmulator
from tests.fakes.device import FakeDevice


class _FakeRunningEmulator(RunningEmulator):
    def __init__(self, launcher: "FakeEmulatorLauncher") -> None:
        self._launcher = launcher

    @property
    def device(self) -> DeviceId:
        return self._launcher.emulator.info.id

    async def stop(self) -> None:
        if self._launcher.emulator.connected:
            self._launcher.stops += 1
            self._launcher.emulator.disconnect()


class FakeEmulatorLauncher(EmulatorLauncher):
    """`emulator` is the device it starts; give the same one to the fake driver."""

    def __init__(self, emulator: FakeDevice, failure: PortError | None = None) -> None:
        self.emulator = emulator
        self.emulator.connected = False
        self.starts = 0
        self.stops = 0
        self._failure = failure

    async def start(self) -> RunningEmulator:
        self.starts += 1
        if self._failure is not None:
            raise self._failure
        self.emulator.connected = True
        return _FakeRunningEmulator(self)
