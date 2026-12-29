# SPDX-License-Identifier: Apache-2.0
"""The Android launcher honors the contract of `EmulatorLauncher`, on a real AVD.

Opt-in: set `BOMBARDA_TEST_AVD` to the name of an AVD listed by `emulator -list-avds`
(CONTRIBUTING.md, section 7). Without it the module is skipped, as in CI. The emulator it starts
is headless and read-only; devices and emulators already connected are not touched.
"""

# ruff: noqa: E402 - nothing of the adapter is imported when there is no AVD to run on

import os

import pytest

AVD = os.environ.get("BOMBARDA_TEST_AVD", "")
if not AVD:
    pytest.skip("BOMBARDA_TEST_AVD names no AVD", allow_module_level=True)

from collections.abc import Sequence
from pathlib import Path

from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.emulator import AVD_VARIABLE, AndroidEmulatorLauncher
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from bombarda.infrastructure.platforms.android.transport.emulator import (
    EmulatorProcess,
    EmulatorTransport,
)
from tests.contracts.avd_home import avd_home
from tests.contracts.emulator_launcher import EmulatorLauncherContract, EmulatorLauncherHarness
from tests.fakes.embedded_adb import forbid_embedded_adb

# Read on import, before a fixture of `conftest.py` changes `HOME`.
_AVD_HOME = avd_home(os.environ)


class RecordingTransport(EmulatorTransport):
    """The real transport, keeping the processes it started."""

    def __init__(self) -> None:
        super().__init__()
        self.processes: list[EmulatorProcess] = []

    def launch(self, command: Sequence[str], log: Path) -> EmulatorProcess:
        process = super().launch(command, log)
        self.processes.append(process)
        return process


class AndroidEmulatorLauncherHarness(EmulatorLauncherHarness):
    def __init__(self, avd: str) -> None:
        adb = AdbTransport()
        self.host = RecordingTransport()
        self.launcher = AndroidEmulatorLauncher(adb, self.host, {**os.environ, AVD_VARIABLE: avd})
        self.driver = AndroidDriver(adb)


def _exists(pid: int) -> bool:
    return Path(f"/proc/{pid}").exists()


@pytest.fixture(autouse=True)
def no_embedded_adb(monkeypatch: pytest.MonkeyPatch) -> None:
    forbid_embedded_adb(monkeypatch)


@pytest.fixture(autouse=True)
def the_avds_of_the_user(monkeypatch: pytest.MonkeyPatch) -> None:
    if _AVD_HOME is not None:
        monkeypatch.setenv("ANDROID_AVD_HOME", _AVD_HOME)


class TestAndroidEmulatorLauncher(EmulatorLauncherContract):
    @pytest.fixture
    def harness(self) -> EmulatorLauncherHarness:
        return AndroidEmulatorLauncherHarness(AVD)


@pytest.mark.asyncio
async def test_the_process_of_a_stopped_emulator_is_gone() -> None:
    harness = AndroidEmulatorLauncherHarness(AVD)

    emulator = await harness.launcher.start()
    try:
        [process] = harness.host.processes
        assert emulator.device.value.startswith("emulator-")
        assert process.poll() is None
    finally:
        await emulator.stop()

    assert process.poll() is not None
    assert not _exists(process.pid)
