# SPDX-License-Identifier: Apache-2.0
"""The `PlatformFactory` of Android (spec §7).

This module imports neither the adapters nor the adb transport. Importing `adbutils` reads
`ANDROID_ADB_SERVER_PORT` and fails on a value that is not a number, which must not stop a command
that needs no device (ADR-0036). The value is checked before the library is loaded (ADR-0042).
"""

import contextlib
import os
from collections.abc import Generator
from typing import TYPE_CHECKING

from bombarda.domain.errors import PortError
from bombarda.domain.ports import (
    CrashSentinel,
    DeviceDriver,
    EmulatorLauncher,
    HostDiagnostics,
    PlatformFactory,
    StaticAnalyzer,
)
from bombarda.infrastructure.platforms import PlatformSettings
from bombarda.infrastructure.platforms.android.server import port_problem

if TYPE_CHECKING:
    from bombarda.infrastructure.platforms.android.diagnostics import AdbListing
    from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport


@contextlib.contextmanager
def _loading_adbutils() -> Generator[None]:
    """Around the imports that load `adbutils`, which an adapter of a device needs."""
    # A port out of range would be found only on the first connection, as an `OverflowError`.
    if problem := port_problem(os.environ):
        raise PortError(f"{problem}; set it to a port from 1 to 65535, or unset it")
    try:
        yield
    except ValueError as error:
        raise PortError(f"adbutils cannot be loaded: {error}") from error


class AndroidPlatformFactory(PlatformFactory):
    def __init__(self, settings: PlatformSettings | None = None) -> None:
        self._settings = settings or PlatformSettings()
        self._transport: AdbTransport | None = None
        self._driver: DeviceDriver | None = None
        self._launcher: EmulatorLauncher | None = None
        self._diagnostics: HostDiagnostics | None = None
        self._analyzer: StaticAnalyzer | None = None
        self._sentinel: CrashSentinel | None = None

    def device_driver(self) -> DeviceDriver:
        if self._driver is None:
            with _loading_adbutils():
                from bombarda.infrastructure.platforms.android.driver import AndroidDriver

            self._driver = AndroidDriver(self._adb())
        return self._driver

    def emulator_launcher(self) -> EmulatorLauncher:
        if self._launcher is None:
            with _loading_adbutils():
                from bombarda.infrastructure.platforms.android.emulator import (
                    AndroidEmulatorLauncher,
                )
                from bombarda.infrastructure.platforms.android.transport.emulator import (
                    EmulatorTransport,
                )

            self._launcher = AndroidEmulatorLauncher(
                self._adb(),
                EmulatorTransport(),
                os.environ,
                configured_avd=self._settings.virtual_device,
            )
        return self._launcher

    def host_diagnostics(self) -> HostDiagnostics:
        if self._diagnostics is None:
            from bombarda.infrastructure.platforms.android.diagnostics import AndroidDiagnostics
            from bombarda.infrastructure.platforms.android.transport.emulator import (
                EmulatorTransport,
            )
            from bombarda.infrastructure.platforms.android.transport.tools import ToolTransport

            self._diagnostics = AndroidDiagnostics(
                ToolTransport(), EmulatorTransport(), _adb_transport, os.environ
            )
        return self._diagnostics

    def static_analyzer(self) -> StaticAnalyzer:
        if self._analyzer is None:
            from bombarda.infrastructure.platforms.android.static_mapper import (
                AndroidStaticAnalyzer,
            )
            from bombarda.infrastructure.platforms.android.transport.aapt2 import Aapt2Transport

            self._analyzer = AndroidStaticAnalyzer(Aapt2Transport())
        return self._analyzer

    def crash_sentinel(self) -> CrashSentinel:
        if self._sentinel is None:
            with _loading_adbutils():
                from bombarda.infrastructure.platforms.android.adb_sources import AdbCrashSources
                from bombarda.infrastructure.platforms.android.sentinel import (
                    AndroidCrashSentinel,
                )
                from bombarda.infrastructure.platforms.android.transport.logcat import (
                    LogcatTransport,
                )

            self._sentinel = AndroidCrashSentinel(AdbCrashSources(LogcatTransport(self._adb())))
        return self._sentinel

    def _adb(self) -> "AdbTransport":
        """The one connection to the adb server, which every adapter shares."""
        if self._transport is None:
            with _loading_adbutils():
                from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport

            self._transport = AdbTransport()
        return self._transport


def _adb_transport() -> "AdbListing":
    from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport

    # Shorter than for a session: `doctor` waits for nothing slow.
    return AdbTransport(timeout=5.0)
