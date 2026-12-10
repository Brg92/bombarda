# SPDX-License-Identifier: Apache-2.0
"""The Android driver honors the contract of `DeviceDriver`, on a real device.

Opt-in: set `BOMBARDA_TEST_DEVICE` to the serial of a connected device or emulator
(CONTRIBUTING.md, section 7). Without it the module is skipped, as in CI.
"""

import gc
import os
from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from tests.contracts.device_driver import DeviceDriverContract, DeviceDriverHarness
from tests.fakes.embedded_adb import forbid_embedded_adb

SERIAL = os.environ.get("BOMBARDA_TEST_DEVICE", "")
if not SERIAL:
    pytest.skip("BOMBARDA_TEST_DEVICE names no device", allow_module_level=True)

# The tests that need an operation of a later task, with the task that completes them. The marks
# are strict: when that task arrives the test passes, the run fails and its line has to go.
_NOT_YET = {
    "test_installs_an_app_and_lists_it": "M2-6",
    "test_does_not_install_files_that_are_not_a_package": "M2-6",
    "test_fetches_an_installed_app_into_the_destination": "M2-6",
    "test_cannot_fetch_an_app_that_is_not_installed": "M2-6",
    "test_runs_the_app_from_a_launch_until_it_is_ended": "M3",
    "test_an_installed_app_is_not_running": "M3",
    "test_types_the_values_of_the_placeholders": "M4",
    "test_types_a_literal_that_looks_like_a_placeholder_as_it_is": "M4",
    "test_the_detail_of_a_result_holds_no_secret": "M3",
    "test_every_operation_needs_a_reachable_device": "M3",
}


@pytest.fixture
def isolated_user_configuration() -> None:
    """Keep the real home: an adb server started here needs the adb key that devices trust."""


class AndroidDeviceDriverHarness(DeviceDriverHarness):
    def __init__(self, directory: Path, serial: str) -> None:
        self.driver = AndroidDriver(AdbTransport())
        self.device = DeviceId(serial)
        self.app = PackageName("com.example.app")
        # Placeholders: the operations that read them are not implemented yet.
        self.artifact = AppArtifact(directory / "app.apk")
        self.broken_artifact = AppArtifact(directory / "broken.apk")
        for artifact in (self.artifact, self.broken_artifact):
            artifact.base.write_bytes(b"\x00\xff")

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
    def harness(self, tmp_path: Path) -> DeviceDriverHarness:
        return AndroidDeviceDriverHarness(tmp_path, SERIAL)

    @pytest.fixture(autouse=True)
    def expectations(self, request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
        forbid_embedded_adb(monkeypatch)
        task = _NOT_YET.get(request.node.originalname)
        if task is not None:
            request.node.add_marker(
                pytest.mark.xfail(raises=NotImplementedError, strict=True, reason=task)
            )
