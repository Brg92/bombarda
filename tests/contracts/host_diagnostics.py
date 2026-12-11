# SPDX-License-Identifier: Apache-2.0
"""The contract of `HostDiagnostics`."""

from abc import ABC, abstractmethod

import pytest

from bombarda.domain.diagnostics import NO_USB_ACCESS, AdbDeviceState, ToolReport
from bombarda.domain.ports import HostDiagnostics


@pytest.mark.asyncio
class HostDiagnosticsContract(ABC):
    @pytest.fixture
    @abstractmethod
    def diagnostics(self) -> HostDiagnostics:
        """A host with a working `adb`, a running server and one ready device."""

    @pytest.fixture
    @abstractmethod
    def ready_serial(self) -> str: ...

    async def test_finds_adb_and_its_version(self, diagnostics: HostDiagnostics) -> None:
        report = await diagnostics.adb()

        assert report.path
        assert report.version

    async def test_says_where_the_server_answers(self, diagnostics: HostDiagnostics) -> None:
        server = await diagnostics.adb_server()

        assert server.answers
        assert server.address
        assert not server.problem

    async def test_lists_the_ready_device_with_its_state(
        self, diagnostics: HostDiagnostics, ready_serial: str
    ) -> None:
        assert AdbDeviceState(ready_serial, "device") in await diagnostics.adb_devices()

    async def test_a_device_it_may_not_open_is_not_usable(
        self, diagnostics: HostDiagnostics
    ) -> None:
        for device in await diagnostics.usb_devices_without_access():
            assert device.state == NO_USB_ACCESS
            assert not device.usable

    async def test_reads_the_same_at_every_call(self, diagnostics: HostDiagnostics) -> None:
        assert await diagnostics.adb_devices() == await diagnostics.adb_devices()
        assert await diagnostics.java() == await diagnostics.java()

    async def test_a_program_without_a_version_is_missing_or_not_run_or_says_why(
        self, diagnostics: HostDiagnostics
    ) -> None:
        reports: list[ToolReport] = [
            await diagnostics.aapt2(),
            await diagnostics.java(),
            await diagnostics.retrace(),
        ]

        for report in reports:
            assert report.version or report.path is None or report.problem

    async def test_does_not_run_the_emulator(self, diagnostics: HostDiagnostics) -> None:
        assert (await diagnostics.emulator()).version is None

    async def test_answers_about_acceleration_and_running_emulators(
        self, diagnostics: HostDiagnostics
    ) -> None:
        assert isinstance(await diagnostics.acceleration_problem(), str)
        for emulator in await diagnostics.emulators_left_running():
            assert emulator.pid > 0
            assert emulator.log_directory
