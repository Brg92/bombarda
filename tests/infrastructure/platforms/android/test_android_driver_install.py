# SPDX-License-Identifier: Apache-2.0
"""`AndroidDriver.install` over a fake transport and files whose manifest is already text."""

from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import DeviceUnavailable, InstallFailed, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.infrastructure.platforms.android.apk import ApkReader
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport
from tests.fakes.apk import FakeManifestDumper, manifest_dump, write_apk

pytestmark = pytest.mark.asyncio

APP = PackageName("dev.bombarda.testapp")
SERIAL = DeviceId("SERIAL1")


def artifact(folder: Path) -> AppArtifact:
    base = manifest_dump(version_code="7", required_split_types="base__density")
    density = manifest_dump(version_code="7", split="config.xxhdpi", split_types="base__density")
    return AppArtifact(
        write_apk(folder / "base.apk", base), (write_apk(folder / "dpi.apk", density),)
    )


def phone(version: str = "7") -> FakeAdbDevice:
    """A device that, after the install, holds the set of `artifact`."""
    paths = "package:/data/app/x/base.apk\npackage:/data/app/x/split_config.xxhdpi.apk\n"
    dump = f"  Package [{APP.value}] (1a2b):\n    versionCode={version} minSdk=24 targetSdk=36\n"
    return FakeAdbDevice("SERIAL1", paths={APP.value: paths}, dumps={APP.value: dump})


def driver_of(transport: FakeAdbTransport) -> AndroidDriver:
    apks = ApkReader(FakeManifestDumper(), locate=lambda: "aapt2")
    return AndroidDriver(transport, apks, timeout_for=lambda size: size + 0.5)


async def test_installs_the_set_with_the_system_adb(tmp_path: Path) -> None:
    transport = FakeAdbTransport(phone(), adb="/usr/bin/adb")
    files = artifact(tmp_path)
    size = files.base.stat().st_size + files.splits[0].stat().st_size

    assert await driver_of(transport).install(SERIAL, files) == APP

    assert transport.installed == [
        ("/usr/bin/adb", "SERIAL1", [files.base, *files.splits], size + 0.5)
    ]


async def test_refuses_an_incomplete_set_before_asking_the_device(tmp_path: Path) -> None:
    transport = FakeAdbTransport(phone(), answers=False, adb=None)

    with pytest.raises(InstallFailed, match="base__density"):
        await driver_of(transport).install(SERIAL, AppArtifact(artifact(tmp_path).base))

    assert transport.installed == []
    assert transport.read == []


async def test_needs_a_reachable_device(tmp_path: Path) -> None:
    transport = FakeAdbTransport(FakeAdbDevice("OTHER"))

    with pytest.raises(DeviceUnavailable):
        await driver_of(transport).install(SERIAL, artifact(tmp_path))

    assert transport.installed == []


async def test_needs_an_adb_on_the_path(tmp_path: Path) -> None:
    transport = FakeAdbTransport(phone(), adb=None)

    with pytest.raises(PortError, match="platform-tools"):
        await driver_of(transport).install(SERIAL, artifact(tmp_path))


async def test_a_refusal_of_the_device_is_a_failed_install(tmp_path: Path) -> None:
    device = phone()
    device.install_answer = (1, "Failure [INSTALL_FAILED_VERSION_DOWNGRADE: older]")

    with pytest.raises(InstallFailed, match="newer version"):
        await driver_of(FakeAdbTransport(device)).install(SERIAL, artifact(tmp_path))


async def test_an_adb_that_never_ends_is_a_failed_install(tmp_path: Path) -> None:
    device = phone()
    device.install_failure = InstallFailed("adb did not finish installing within 120 s")

    with pytest.raises(InstallFailed, match="did not finish"):
        await driver_of(FakeAdbTransport(device)).install(SERIAL, artifact(tmp_path))


async def test_a_device_lost_during_the_install_is_unavailable(tmp_path: Path) -> None:
    device = phone()
    device.install_answer = (1, "adb: failed to read copy response")
    device.lost_in_install = True

    with pytest.raises(DeviceUnavailable):
        await driver_of(FakeAdbTransport(device)).install(SERIAL, artifact(tmp_path))


async def test_does_not_take_success_for_a_missing_split(tmp_path: Path) -> None:
    device = phone()
    device.paths[APP.value] = "package:/data/app/x/base.apk\n"

    with pytest.raises(InstallFailed, match=r"does not hold split_config\.xxhdpi\.apk"):
        await driver_of(FakeAdbTransport(device)).install(SERIAL, artifact(tmp_path))


async def test_does_not_take_success_for_another_version(tmp_path: Path) -> None:
    device = phone(version="6")

    with pytest.raises(InstallFailed, match="version code 6 on the device instead of 7"):
        await driver_of(FakeAdbTransport(device)).install(SERIAL, artifact(tmp_path))
