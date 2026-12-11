# SPDX-License-Identifier: Apache-2.0
"""The listing of the devices and their third-party apps (ADR-0038)."""

from collections.abc import Sequence

import pytest

from bombarda.application.list_targets import DeviceListing, list_targets
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver

pytestmark = pytest.mark.asyncio

_APP = PackageName("com.example.app")


async def test_nothing_is_listed_without_a_device() -> None:
    assert await list_targets(FakeDeviceDriver()) == []


async def test_lists_each_device_with_its_apps() -> None:
    first = FakeDevice(device_info("first"), [_APP])
    first.versions[_APP] = ("1.2.3", 45)
    second = FakeDevice(device_info("second"))

    listings = await list_targets(FakeDeviceDriver(first, second))

    assert listings == [
        DeviceListing(first.info, (InstalledApp(_APP, "1.2.3", 45),)),
        DeviceListing(second.info),
    ]


async def test_a_device_that_cannot_be_read_does_not_hide_the_others() -> None:
    failure = DeviceUnavailable("gone")

    class Unplugged(FakeDeviceDriver):
        async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]:
            if device.value == "first":
                raise failure
            return await super().list_apps(device)

    first = FakeDevice(device_info("first"))
    second = FakeDevice(device_info("second"), [_APP])

    listings = await list_targets(Unplugged(first, second))

    assert listings == [
        DeviceListing(first.info, error=failure),
        DeviceListing(second.info, (InstalledApp(_APP, None, None),)),
    ]
