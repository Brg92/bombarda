# SPDX-License-Identifier: Apache-2.0
"""The fake platform that proves the core does not depend on Android (ADR-0003)."""

from bombarda.domain.ports import (
    CrashSentinel,
    DeviceDriver,
    EmulatorLauncher,
    HostDiagnostics,
    PlatformFactory,
    StaticAnalyzer,
)
from tests.fakes.crash_sentinel import FakeCrashSentinel
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.diagnostics import FakeHostDiagnostics
from tests.fakes.emulator_launcher import FakeEmulatorLauncher
from tests.fakes.static_analyzer import FakeStaticAnalyzer


class FakePlatformFactory(PlatformFactory):
    """Hands out a fake driver, a fake launcher, a fake host, a fake analyzer and a fake sentinel.

    By default no device is connected, the launcher starts an emulator that the driver lists, the
    analyzer knows no app and the sentinel sees no crash.
    """

    def __init__(
        self,
        driver: FakeDeviceDriver | None = None,
        launcher: FakeEmulatorLauncher | None = None,
        diagnostics: FakeHostDiagnostics | None = None,
        analyzer: FakeStaticAnalyzer | None = None,
        sentinel: FakeCrashSentinel | None = None,
    ) -> None:
        if launcher is None:
            launcher = FakeEmulatorLauncher(FakeDevice(device_info("fake-emulator")))
        if driver is None:
            driver = FakeDeviceDriver(launcher.emulator)
        self.driver = driver
        self.launcher = launcher
        self.diagnostics = FakeHostDiagnostics() if diagnostics is None else diagnostics
        self.analyzer = FakeStaticAnalyzer({}) if analyzer is None else analyzer
        self.sentinel = FakeCrashSentinel() if sentinel is None else sentinel

    def device_driver(self) -> DeviceDriver:
        return self.driver

    def emulator_launcher(self) -> EmulatorLauncher:
        return self.launcher

    def host_diagnostics(self) -> HostDiagnostics:
        return self.diagnostics

    def static_analyzer(self) -> StaticAnalyzer:
        return self.analyzer

    def crash_sentinel(self) -> CrashSentinel:
        return self.sentinel
