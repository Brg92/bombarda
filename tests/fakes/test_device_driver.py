# SPDX-License-Identifier: Apache-2.0
"""What the fake driver can do beyond the contract, for application tests (state machine §7.2)."""

import pytest

from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import BackCommand, LaunchAppCommand, StopAppCommand
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import PackageName
from bombarda.domain.installed_app import InstalledApp
from tests.fakes.device import FakeDevice
from tests.fakes.device_driver import FakeDeviceDriver

APP = PackageName("com.example.app")

pytestmark = pytest.mark.asyncio


async def test_records_the_commands_and_fails_the_chosen_ones() -> None:
    fake = FakeDevice(apps=[APP])
    driver = FakeDeviceDriver(fake)
    failed = CommandResult(CommandStatus.FAILED, "scripted")
    driver.answer(1, failed)
    driver.answer(2, DeviceUnavailable("scripted"))
    device = fake.info.id

    first = await driver.execute(device, APP, LaunchAppCommand(), {})
    second = await driver.execute(device, APP, BackCommand(), {})
    with pytest.raises(DeviceUnavailable):
        await driver.execute(device, APP, StopAppCommand(), {})

    assert first.status is CommandStatus.DONE
    assert second == failed
    assert driver.executed == [LaunchAppCommand(), BackCommand(), StopAppCommand()]


async def test_a_dead_process_ignores_a_start_without_a_stop() -> None:
    fake = FakeDevice(apps=[APP])
    driver = FakeDeviceDriver(fake)
    device = fake.info.id
    await driver.execute(device, APP, LaunchAppCommand(), {})
    fake.crash(APP)

    await driver.execute(device, APP, LaunchAppCommand(), {})
    assert not await driver.is_running(device, APP)

    await driver.execute(device, APP, StopAppCommand(), {})
    await driver.execute(device, APP, LaunchAppCommand(), {})
    assert await driver.is_running(device, APP)


async def test_a_disconnected_device_is_not_listed_and_cannot_be_reached() -> None:
    fake = FakeDevice(apps=[APP])
    driver = FakeDeviceDriver(fake)

    fake.disconnect()

    assert await driver.list_devices() == []
    with pytest.raises(DeviceUnavailable):
        await driver.list_apps(fake.info.id)


async def test_lists_the_apps_with_the_versions_the_device_reports() -> None:
    other = PackageName("org.example.other")
    fake = FakeDevice(apps=[other, APP])
    fake.versions[APP] = ("1.0", 1)

    assert await FakeDeviceDriver(fake).list_apps(fake.info.id) == [
        InstalledApp(APP, "1.0", 1),
        InstalledApp(other, None, None),
    ]
