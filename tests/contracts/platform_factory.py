# SPDX-License-Identifier: Apache-2.0
"""The contract of `PlatformFactory`."""

import socket
import subprocess
from abc import ABC, abstractmethod
from typing import NoReturn

import pytest

from bombarda.domain.ports import (
    CrashSentinel,
    DeviceDriver,
    EmulatorLauncher,
    HostDiagnostics,
    PlatformFactory,
    StaticAnalyzer,
)


def _refused(*args: object, **kwargs: object) -> NoReturn:
    raise AssertionError("making an adapter connected or started a process")


class PlatformFactoryContract(ABC):
    @pytest.fixture
    @abstractmethod
    def factory(self) -> PlatformFactory: ...

    def test_makes_a_device_driver(self, factory: PlatformFactory) -> None:
        assert isinstance(factory.device_driver(), DeviceDriver)

    def test_returns_the_same_driver_at_every_call(self, factory: PlatformFactory) -> None:
        assert factory.device_driver() is factory.device_driver()

    def test_makes_an_emulator_launcher(self, factory: PlatformFactory) -> None:
        assert isinstance(factory.emulator_launcher(), EmulatorLauncher)

    def test_returns_the_same_launcher_at_every_call(self, factory: PlatformFactory) -> None:
        assert factory.emulator_launcher() is factory.emulator_launcher()

    def test_returns_the_same_host_diagnostics_at_every_call(
        self, factory: PlatformFactory
    ) -> None:
        assert isinstance(factory.host_diagnostics(), HostDiagnostics)
        assert factory.host_diagnostics() is factory.host_diagnostics()

    def test_returns_the_same_static_analyzer_at_every_call(self, factory: PlatformFactory) -> None:
        assert isinstance(factory.static_analyzer(), StaticAnalyzer)
        assert factory.static_analyzer() is factory.static_analyzer()

    def test_returns_the_same_crash_sentinel_at_every_call(self, factory: PlatformFactory) -> None:
        assert isinstance(factory.crash_sentinel(), CrashSentinel)
        assert factory.crash_sentinel() is factory.crash_sentinel()

    def test_making_the_adapters_connects_nowhere_and_starts_no_process(
        self, factory: PlatformFactory, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(socket.socket, "connect", _refused)
        monkeypatch.setattr(socket.socket, "connect_ex", _refused)
        monkeypatch.setattr(subprocess.Popen, "__init__", _refused)

        factory.device_driver()
        factory.emulator_launcher()
        factory.host_diagnostics()
        factory.static_analyzer()
        factory.crash_sentinel()
