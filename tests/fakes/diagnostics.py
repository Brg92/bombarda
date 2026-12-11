# SPDX-License-Identifier: Apache-2.0
"""A host described by the answers it gives to `doctor`."""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field

from bombarda.domain.diagnostics import (
    AdbDeviceState,
    AdbServerReport,
    BombardaEmulator,
    JavaReport,
    RetraceReport,
    ToolReport,
)
from bombarda.domain.errors import PortError
from bombarda.domain.ports import HostDiagnostics

SDK = "/sdk"


def _adb() -> ToolReport:
    return ToolReport(f"{SDK}/platform-tools/adb", "1.0.41 (37.0.3)")


def _server() -> AdbServerReport:
    return AdbServerReport("127.0.0.1:5037", answers=True, local=True)


def _aapt2() -> ToolReport:
    return ToolReport(f"{SDK}/build-tools/36.1.0/aapt2", "2.20-14042983")


def _java() -> JavaReport:
    return JavaReport("/jdk/bin/java", "21.0.8", major=21)


def _retrace() -> RetraceReport:
    return RetraceReport(f"{SDK}/cmdline-tools/latest/bin/retrace", "9.6.0")


def _emulator() -> ToolReport:
    return ToolReport(f"{SDK}/emulator/emulator")


@dataclass
class FakeHostDiagnostics(HostDiagnostics):
    """A host where every check passes, unless told otherwise."""

    adb_report: ToolReport = field(default_factory=_adb)
    server: AdbServerReport = field(default_factory=_server)
    devices: tuple[AdbDeviceState, ...] = (AdbDeviceState("SERIAL1", "device"),)
    listing_failure: PortError | None = None
    blocked: tuple[AdbDeviceState, ...] = ()
    aapt2_report: ToolReport = field(default_factory=_aapt2)
    java_report: JavaReport = field(default_factory=_java)
    retrace_report: RetraceReport = field(default_factory=_retrace)
    emulator_report: ToolReport = field(default_factory=_emulator)
    acceleration: str = ""
    left_running: tuple[BombardaEmulator, ...] = ()
    # Methods that never answer.
    hanging: frozenset[str] = frozenset()
    # Seconds each method takes, to finish them out of order.
    delays: dict[str, float] = field(default_factory=dict[str, float])

    async def adb(self) -> ToolReport:
        await self._answer("adb")
        return self.adb_report

    async def adb_server(self) -> AdbServerReport:
        await self._answer("adb_server")
        return self.server

    async def adb_devices(self) -> Sequence[AdbDeviceState]:
        await self._answer("adb_devices")
        if self.listing_failure is not None:
            raise self.listing_failure
        return self.devices

    async def usb_devices_without_access(self) -> Sequence[AdbDeviceState]:
        await self._answer("usb_devices_without_access")
        return self.blocked

    async def aapt2(self) -> ToolReport:
        await self._answer("aapt2")
        return self.aapt2_report

    async def java(self) -> JavaReport:
        await self._answer("java")
        return self.java_report

    async def retrace(self) -> RetraceReport:
        await self._answer("retrace")
        return self.retrace_report

    async def emulator(self) -> ToolReport:
        await self._answer("emulator")
        return self.emulator_report

    async def acceleration_problem(self) -> str:
        await self._answer("acceleration_problem")
        return self.acceleration

    async def emulators_left_running(self) -> Sequence[BombardaEmulator]:
        await self._answer("emulators_left_running")
        return self.left_running

    async def _answer(self, method: str) -> None:
        if method in self.hanging:
            await asyncio.Event().wait()
        await asyncio.sleep(self.delays.get(method, 0))
