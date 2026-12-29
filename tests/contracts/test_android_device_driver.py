# SPDX-License-Identifier: Apache-2.0
"""The Android driver honors the contract of `DeviceDriver`, on a real device.

Opt-in: set `BOMBARDA_TEST_DEVICE` to the serial of a connected device or emulator
(CONTRIBUTING.md, section 7). Without it the module is skipped, as in CI.

It installs the app of `fixtures/install-app/` and uninstalls it around each test. Nothing else
on the device is changed.
"""

# ruff: noqa: E402 - nothing of the adapter is imported when there is no device to run on

import os

import pytest

SERIAL = os.environ.get("BOMBARDA_TEST_DEVICE", "")
if not SERIAL:
    pytest.skip("BOMBARDA_TEST_DEVICE names no device", allow_module_level=True)

import gc
import subprocess
from collections.abc import Iterator
from pathlib import Path

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from tests.contracts.device_driver import DeviceDriverContract, DeviceDriverHarness
from tests.fakes.embedded_adb import forbid_embedded_adb

APP = PackageName("dev.bombarda.testapp")
BUILT = Path(__file__).resolve().parents[2] / "fixtures" / "install-app" / "dist"

# The tests that need an operation of a later task, with the task that completes them. The marks
# are strict: when that task arrives the test passes, the run fails and its line has to go.
_NOT_YET = {
    "test_runs_the_app_from_a_launch_until_it_is_ended[kill]": "M3",
    "test_types_the_values_of_the_placeholders": "M4",
    "test_types_a_literal_that_looks_like_a_placeholder_as_it_is": "M4",
    "test_the_detail_of_a_result_holds_no_secret": "M4",
}


def _uninstall(serial: str) -> None:
    """Remove the test app, which may not be there."""
    subprocess.run(["adb", "-s", serial, "uninstall", APP.value], capture_output=True, check=False)


@pytest.fixture
def isolated_user_configuration() -> None:
    """Keep the real home: an adb server started here needs the adb key that devices trust."""


class AndroidDeviceDriverHarness(DeviceDriverHarness):
    def __init__(self, directory: Path, serial: str) -> None:
        self.driver = AndroidDriver(AdbTransport())
        self.device = DeviceId(serial)
        self.app = APP
        self.artifact = AppArtifact(BUILT / "app.apk")
        self.incomplete_artifact = AppArtifact(BUILT / "base-master.apk")
        self.broken_artifact = AppArtifact(directory / "broken.apk")
        self.broken_artifact.base.write_bytes(b"\x00\xff")

    async def typed_text(self) -> str:
        raise NotImplementedError("M4")  # reading the screen arrives with the UI adapter


class TestAndroidDeviceDriver(DeviceDriverContract):
    # `adbutils` leaves the socket of a refused request to the garbage collector, and this test
    # asks for a device the server does not know.
    @pytest.mark.filterwarnings("ignore::ResourceWarning")
    @pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning")
    async def test_every_operation_needs_a_reachable_device(
        self, harness: DeviceDriverHarness, tmp_path: Path
    ) -> None:
        try:
            await super().test_every_operation_needs_a_reachable_device(harness, tmp_path)
        finally:
            gc.collect()  # while the filters above still apply

    @pytest.fixture
    def harness(self, tmp_path: Path) -> Iterator[DeviceDriverHarness]:
        _uninstall(SERIAL)
        yield AndroidDeviceDriverHarness(tmp_path, SERIAL)
        _uninstall(SERIAL)

    @pytest.fixture(autouse=True)
    def expectations(self, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
        forbid_embedded_adb(monkeypatch)
        task = _NOT_YET.get(request.node.name)
        if task is not None:
            request.node.add_marker(
                pytest.mark.xfail(raises=NotImplementedError, strict=True, reason=task)
            )
