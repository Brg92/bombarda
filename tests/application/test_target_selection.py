# SPDX-License-Identifier: Apache-2.0
"""The choice of the app of the session device (ADR-0043)."""

from collections.abc import Sequence

import pytest

from bombarda.application.target_selection import SelectionFailed, select_app
from bombarda.domain.errors import CommandFailed
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from tests.fakes.chooser import FakeTargetChooser
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver

_DEVICE = DeviceId("R5CT000000")


def _driver(*apps: str) -> FakeDeviceDriver:
    return FakeDeviceDriver(
        FakeDevice(device_info(_DEVICE.value), apps=[PackageName(app) for app in apps])
    )


@pytest.mark.asyncio
async def test_the_apps_are_offered_sorted_by_package() -> None:
    chooser = FakeTargetChooser(app="com.example.b")

    chosen = await select_app(_driver("com.example.b", "com.example.a"), _DEVICE, chooser)

    assert chosen == PackageName("com.example.b")
    assert chooser.apps_offered == [(_DEVICE.value, ["com.example.a", "com.example.b"])]


@pytest.mark.asyncio
async def test_a_device_without_third_party_apps_offers_nothing() -> None:
    chooser = FakeTargetChooser(app="com.example.a")

    with pytest.raises(SelectionFailed) as raised:
        await select_app(_driver(), _DEVICE, chooser)

    assert str(raised.value) == "R5CT000000 has no third-party apps: pass --apk to install one"
    assert chooser.apps_offered == []


@pytest.mark.asyncio
async def test_apps_that_cannot_be_read_are_said_so() -> None:
    class Broken(FakeDeviceDriver):
        async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]:
            raise CommandFailed("pm failed")

    with pytest.raises(SelectionFailed) as raised:
        await select_app(Broken(), _DEVICE, FakeTargetChooser())

    assert str(raised.value) == (
        "the apps of R5CT000000 cannot be read: pm failed; pass --apk to install one"
    )
