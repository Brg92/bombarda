# SPDX-License-Identifier: Apache-2.0
"""The Android sentinel honors the contract of `CrashSentinel`, on a real device (ADR-0050).

Opt-in: set `BOMBARDA_TEST_DEVICE` to the serial of a connected device or emulator
(CONTRIBUTING.md, section 7). Without it the module is skipped, as in CI.

It installs the committed dummy app if the device does not have it, crashes it through the
deep link DL-01 (`fixtures/dummy-app/README.md`) and uninstalls it afterwards only if it
installed it. Nothing else on the device is changed, and the adb server is never restarted.
"""

# ruff: noqa: E402 - nothing of the adapter is imported when there is no device to run on

import os

import pytest

SERIAL = os.environ.get("BOMBARDA_TEST_DEVICE", "")
if not SERIAL:
    pytest.skip("BOMBARDA_TEST_DEVICE names no device", allow_module_level=True)

import asyncio
import subprocess
from collections.abc import AsyncIterator
from pathlib import Path
from urllib.parse import quote

import pytest_asyncio

from bombarda.domain.command_result import CommandStatus
from bombarda.domain.commands import SendIntentCommand
from bombarda.domain.crash import CrashKind
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.intent import IntentSpec
from bombarda.infrastructure.platforms.android.adb_sources import AdbCrashSources
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.sentinel import AndroidCrashSentinel
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from bombarda.infrastructure.platforms.android.transport.logcat import LogcatStream, LogcatTransport
from tests.contracts.crash_sentinel import CrashSentinelContract, CrashSentinelHarness
from tests.fakes.embedded_adb import forbid_embedded_adb

APP = PackageName("dev.bombarda.dummy")
APK = Path(__file__).resolve().parents[2] / "fixtures" / "dummy-app" / "dist" / "dummy.apk"

# Long enough for the report, the record and the settle of the scanner: the sentinel waits at
# most its grace (2 s) and a quarter of a second of silence for the other half of a crash.
SETTLE_SECONDS = 3.5

# The tests that need an operation of a later task, with the task that completes them. The marks
# are strict: when that task arrives the test passes, the run fails and its line has to go.
_NOT_YET = {
    "test_yields_nothing_when_a_command_ends_the_process[KillProcessCommand]": "M4-6",
    "test_yields_nothing_when_a_command_ends_the_process[ClearAppDataCommand]": "M4",
    "test_yields_nothing_when_a_permission_is_revoked": "M4",
}


def _adb(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["adb", "-s", SERIAL, *arguments], capture_output=True, text=True, check=False
    )


def _installed() -> bool:
    return f"package:{APP.value}" in _adb("shell", "pm", "list", "packages", APP.value).stdout


class CuttableTransport(LogcatTransport):
    """The transport of the sentinel, which can lose the adb server for good."""

    def __init__(self, adb: AdbTransport) -> None:
        super().__init__(adb)
        self._adb_server = adb
        self._cut = False
        self.streams: list[LogcatStream] = []

    def server_answers(self) -> bool:
        return not self._cut and self._adb_server.server_answers()

    async def open_stream(self, serial: str, buffers: str, since: float) -> LogcatStream:
        stream = await super().open_stream(serial, buffers, since)
        self.streams.append(stream)
        return stream

    async def cut(self) -> None:
        """Make the server unreachable for the sentinel and end the streams it has."""
        self._cut = True
        for stream in self.streams:
            await stream.close()

    async def release(self) -> None:
        for stream in self.streams:
            await stream.close()


class AndroidCrashSentinelHarness(CrashSentinelHarness):
    permission = "android.permission.CAMERA"
    timeout = 20.0
    # The dummy app logs a caught exception and a StrictMode violation at every start (LOW-01,
    # LOW-02): they are findings of their own, and the contract is about crashes.
    background_kinds = frozenset({CrashKind.NON_FATAL, CrashKind.STRICT_MODE})

    def __init__(self) -> None:
        adb = AdbTransport()
        self.transport = CuttableTransport(adb)
        self.sentinel = AndroidCrashSentinel(AdbCrashSources(self.transport))
        self.driver = AndroidDriver(adb)
        self.device = DeviceId(SERIAL)
        self.app = APP

    async def crash(self, message: str) -> None:
        """DL-01: the item of a deep link is parsed as a number, and the message names it."""
        intent = IntentSpec(
            action="android.intent.action.VIEW", data_uri=f"dummy://item/{quote(message, safe='')}"
        )
        result = await self.driver.execute(self.device, self.app, SendIntentCommand(intent), {})
        assert result.status is CommandStatus.DONE, result.detail

    async def settle(self) -> None:
        await asyncio.sleep(SETTLE_SECONDS)

    async def lose_capture(self) -> None:
        await self.transport.cut()


class TestAndroidCrashSentinel(CrashSentinelContract):
    @pytest_asyncio.fixture
    async def harness(  # pyright: ignore[reportIncompatibleVariableOverride]
        self,
    ) -> AsyncIterator[CrashSentinelHarness]:
        installed_here = not _installed()
        if installed_here:
            assert _adb("install", "-r", str(APK)).returncode == 0
        harness = AndroidCrashSentinelHarness()
        try:
            yield harness
        finally:
            await harness.transport.release()
            _adb("shell", "am", "force-stop", APP.value)
            if installed_here:
                _adb("uninstall", APP.value)

    @pytest.fixture
    def isolated_user_configuration(self) -> None:
        """Keep the real home: an adb server started here needs the adb key that devices trust."""

    @pytest.fixture(autouse=True)
    def expectations(self, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
        forbid_embedded_adb(monkeypatch)
        task = _NOT_YET.get(request.node.name)
        if task is not None:
            request.node.add_marker(
                pytest.mark.xfail(raises=NotImplementedError, strict=True, reason=task)
            )
