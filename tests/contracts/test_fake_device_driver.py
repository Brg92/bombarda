# SPDX-License-Identifier: Apache-2.0
"""The fake driver honors the contract of `DeviceDriver`."""

from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.identity import PackageName
from tests.contracts.device_driver import DeviceDriverContract, DeviceDriverHarness
from tests.fakes.device import FakeDevice, write_package
from tests.fakes.device_driver import FakeDeviceDriver


class FakeDeviceDriverHarness(DeviceDriverHarness):
    def __init__(self, directory: Path) -> None:
        # Apps that are there before `app` is installed, so that the list has an order to keep.
        self._fake = FakeDevice(
            apps=[PackageName("org.example.other"), PackageName("com.example.other")]
        )
        self.driver = FakeDeviceDriver(self._fake)
        self.device = self._fake.info.id
        self.app = PackageName("com.example.app")
        self.artifact = write_package(directory / "app.apk", self.app)
        broken = directory / "broken.apk"
        broken.write_bytes(b"\x00\xff")
        self.broken_artifact = AppArtifact(broken)
        self.incomplete_artifact = write_package(
            directory / "incomplete.apk", self.app, needs_split=True
        )

    async def typed_text(self) -> str:
        return self._fake.focused_text


class TestFakeDeviceDriver(DeviceDriverContract):
    @pytest.fixture
    def harness(self, tmp_path: Path) -> DeviceDriverHarness:
        return FakeDeviceDriverHarness(tmp_path)
