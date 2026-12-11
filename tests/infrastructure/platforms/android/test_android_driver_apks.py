# SPDX-License-Identifier: Apache-2.0
"""`AndroidDriver.install` of an `.apks` archive, over a fake transport."""

from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import InstallFailed
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.infrastructure.platforms.android.apk import ApkReader
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from tests.fakes import toc as pb
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport, getprop
from tests.fakes.apk import FakeManifestDumper, manifest_dump, write_apk

pytestmark = pytest.mark.asyncio

APP = PackageName("dev.bombarda.testapp")
SERIAL = DeviceId("SERIAL1")
PATHS = "package:/data/app/x/base.apk\npackage:/data/app/x/split_config.xxhdpi.apk\n"
VERSIONS = f"  Package [{APP.value}] (1a2b):\n    versionCode=7 minSdk=24 targetSdk=36\n"


def archive(folder: Path) -> Path:
    base = manifest_dump(version_code="7", required_split_types="base__density")
    dense = manifest_dump(version_code="7", split="config.xxhdpi", split_types="base__density")

    def apk(name: str, dump: str) -> bytes:
        return write_apk(folder / name, dump).read_bytes()

    def split(path: str, dpi: int, other: int) -> bytes:
        aim = pb.targeting(density=pb.density(dpi, alternatives=[other]))
        return pb.split(path, aimed=aim)

    table = pb.toc(
        pb.variant(
            pb.module(
                "base",
                pb.split("splits/base-master.apk", master=True),
                split("splits/base-xxhdpi.apk", 480, 160),
                split("splits/base-mdpi.apk", 160, 480),
            )
        )
    )
    members = {
        "splits/base-master.apk": apk("master.apk", base),
        "splits/base-xxhdpi.apk": apk("xxhdpi.apk", dense),
        "splits/base-mdpi.apk": b"never written",
    }
    return pb.write_apks(folder / "app.apks", table, members)


def phone(**properties: str) -> FakeAdbDevice:
    read = {"ro__build__version__sdk": "34", "ro__sf__lcd_density": "420"} | properties
    return FakeAdbDevice(
        "SERIAL1",
        properties=getprop(**read),
        paths={APP.value: PATHS},
        dumps={APP.value: VERSIONS},
    )


def driver_of(transport: FakeAdbTransport) -> AndroidDriver:
    return AndroidDriver(transport, ApkReader(FakeManifestDumper(), locate=lambda: "aapt2"))


async def test_installs_the_splits_for_the_device_and_removes_the_copies(tmp_path: Path) -> None:
    transport = FakeAdbTransport(phone())

    assert await driver_of(transport).install(SERIAL, AppArtifact(archive(tmp_path))) == APP

    ((_, _, files, _),) = transport.installed
    assert [file.name for file in files] == ["base-master.apk", "base-xxhdpi.apk"]
    assert not files[0].parent.exists()
    assert transport.asked_density == []


async def test_asks_the_window_manager_for_a_density_no_property_names(tmp_path: Path) -> None:
    transport = FakeAdbTransport(phone(ro__sf__lcd_density=""))

    await driver_of(transport).install(SERIAL, AppArtifact(archive(tmp_path)))

    assert transport.asked_density == ["SERIAL1"]


async def test_removes_the_copies_of_a_failed_install(tmp_path: Path) -> None:
    device = phone()
    device.install_answer = (1, "Failure [INSTALL_FAILED_OLDER_SDK]\n")
    transport = FakeAdbTransport(device)

    with pytest.raises(InstallFailed, match="OLDER_SDK"):
        await driver_of(transport).install(SERIAL, AppArtifact(archive(tmp_path)))

    ((_, _, files, _),) = transport.installed
    assert not files[0].parent.exists()


async def test_refuses_other_files_beside_the_archive(tmp_path: Path) -> None:
    path = archive(tmp_path)
    transport = FakeAdbTransport(phone())

    with pytest.raises(InstallFailed, match="give it without others"):
        await driver_of(transport).install(SERIAL, AppArtifact(path, (tmp_path / "xxhdpi.apk",)))

    assert transport.installed == []


async def test_refuses_an_archive_among_the_splits(tmp_path: Path) -> None:
    path = archive(tmp_path)

    with pytest.raises(InstallFailed, match="give it without other files"):
        await driver_of(FakeAdbTransport(phone())).install(
            SERIAL, AppArtifact(tmp_path / "master.apk", (path,))
        )


async def test_refuses_an_archive_it_cannot_select_from_before_the_device(tmp_path: Path) -> None:
    table = pb.toc(pb.variant(aimed={5: pb.field(1, b"x")}))
    path = pb.write_apks(tmp_path / "app.apks", table, {})
    transport = FakeAdbTransport(phone(), answers=False)

    with pytest.raises(InstallFailed, match="texture"):
        await driver_of(transport).install(SERIAL, AppArtifact(path))

    assert transport.read == []
