# SPDX-License-Identifier: Apache-2.0
"""What the fake driver can do beyond the contract, for application tests (state machine §7.2)."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import BackCommand, LaunchAppCommand, StopAppCommand
from bombarda.domain.errors import CaptureFailed, DeviceUnavailable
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


async def test_fetches_the_files_given_for_an_app_under_their_names(tmp_path: Path) -> None:
    source, destination = tmp_path / "source", tmp_path / "destination"
    source.mkdir()
    destination.mkdir()
    base, split = source / "base.apk", source / "split_config.x86_64.apk"
    base.write_bytes(b"base")
    split.write_bytes(b"split")
    fake = FakeDevice(apps=[APP])
    fake.files[APP] = (base, split)

    artifact = await FakeDeviceDriver(fake).fetch_artifact(fake.info.id, APP, destination)

    assert artifact == AppArtifact(
        destination / "base.apk", (destination / "split_config.x86_64.apk",)
    )
    assert artifact.splits[0].read_bytes() == b"split"


async def test_fetches_one_package_file_by_default_and_refuses_an_app_not_installed(
    tmp_path: Path,
) -> None:
    fake = FakeDevice(apps=[APP])
    driver = FakeDeviceDriver(fake)

    artifact = await driver.fetch_artifact(fake.info.id, APP, tmp_path)

    assert artifact == AppArtifact(tmp_path / f"{APP.value}.apk")
    with pytest.raises(CaptureFailed):
        await driver.fetch_artifact(fake.info.id, PackageName("org.example.other"), tmp_path)


async def test_the_device_clock_is_the_host_clock_plus_its_skew() -> None:
    host = datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    device = FakeDevice()
    device.host_now = lambda: host
    device.clock_skew = timedelta(minutes=-7, seconds=3)

    assert await FakeDeviceDriver(device).device_time(device.info.id) == host + device.clock_skew
