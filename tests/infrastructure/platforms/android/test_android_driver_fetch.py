# SPDX-License-Identifier: Apache-2.0
"""Pulling the files of an installed app."""

from pathlib import Path

import pytest

from bombarda.domain.errors import CaptureFailed, DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport

pytestmark = pytest.mark.asyncio

APP = PackageName("com.example.app")
SERIAL = DeviceId("SERIAL1")
FOLDER = "/data/app/~~x==/com.example.app-y=="
BASE = f"{FOLDER}/base.apk"
SPLIT = f"{FOLDER}/split_config.x86_64.apk"


def phone(*paths: str) -> FakeAdbDevice:
    listed = "".join(f"package:{path}\n" for path in paths)
    files = {path: path.encode() for path in paths}
    return FakeAdbDevice("SERIAL1", paths={APP.value: listed}, files=files)


def contents(files: list[Path]) -> list[bytes]:
    return [path.read_bytes() for path in files]


def left_in(folder: Path) -> list[Path]:
    return sorted(folder.iterdir())


async def fetch(device: FakeAdbDevice, destination: Path) -> list[Path]:
    driver = AndroidDriver(FakeAdbTransport(device))
    artifact = await driver.fetch_artifact(SERIAL, APP, destination)
    return [artifact.base, *artifact.splits]


async def test_copies_every_file_under_its_own_name_the_base_first(tmp_path: Path) -> None:
    pulled = await fetch(phone(SPLIT, BASE), tmp_path)

    assert pulled == [tmp_path / "base.apk", tmp_path / "split_config.x86_64.apk"]
    assert contents(pulled) == [BASE.encode(), SPLIT.encode()]
    assert left_in(tmp_path) == sorted(pulled)


async def test_takes_the_only_file_as_the_base_whatever_its_name(tmp_path: Path) -> None:
    pulled = await fetch(phone("/system/app/Deskclock/Deskclock.apk"), tmp_path)

    assert pulled == [tmp_path / "Deskclock.apk"]


async def test_cannot_fetch_an_app_that_is_not_installed(tmp_path: Path) -> None:
    with pytest.raises(CaptureFailed, match=r"com\.example\.app is not installed"):
        await fetch(FakeAdbDevice("SERIAL1"), tmp_path)


async def test_cannot_fetch_from_a_device_that_is_not_there(tmp_path: Path) -> None:
    with pytest.raises(DeviceUnavailable):
        await fetch(FakeAdbDevice("OTHER"), tmp_path)


async def test_refuses_an_answer_that_is_not_a_list_of_files(tmp_path: Path) -> None:
    device = FakeAdbDevice("SERIAL1", paths={APP.value: "Error: unknown command\n"})

    with pytest.raises(PortError, match="could not be listed: Error: unknown command"):
        await fetch(device, tmp_path)


@pytest.mark.parametrize(
    ("paths", "reason"),
    [
        ((BASE, "/data/other/base.apk"), "two files of the app are named base.apk"),
        ((SPLIT, f"{FOLDER}/split_feature.apk"), "no base.apk"),
        ((f"{FOLDER}/.hidden.apk",), "unexpected file"),
        ((f"{FOLDER}/base.odex",), "unexpected file"),
    ],
)
async def test_refuses_files_it_cannot_keep(
    tmp_path: Path, paths: tuple[str, ...], reason: str
) -> None:
    with pytest.raises(CaptureFailed, match=reason):
        await fetch(phone(*paths), tmp_path)

    assert left_in(tmp_path) == []


async def test_a_file_copied_in_part_is_an_error_and_nothing_stays(tmp_path: Path) -> None:
    device = phone(BASE, SPLIT)
    device.sizes[SPLIT] = "100000\n"

    with pytest.raises(CaptureFailed, match="copied only in part"):
        await fetch(device, tmp_path)

    assert left_in(tmp_path) == []


async def test_a_size_that_cannot_be_read_is_an_error(tmp_path: Path) -> None:
    device = phone(BASE)
    device.sizes[BASE] = f"stat: '{BASE}': Permission denied\n"

    with pytest.raises(CaptureFailed, match=r"size of .* could not be read"):
        await fetch(device, tmp_path)


async def test_a_copy_that_fails_leaves_nothing(tmp_path: Path) -> None:
    device = phone(BASE, SPLIT)
    device.unreadable = SPLIT

    with pytest.raises(CaptureFailed, match="could not be copied"):
        await fetch(device, tmp_path)

    assert left_in(tmp_path) == []


async def test_a_device_lost_during_a_copy_is_unavailable(tmp_path: Path) -> None:
    device = phone(BASE)
    device.unreadable = BASE
    device.lost_in_pull = True

    with pytest.raises(DeviceUnavailable):
        await fetch(device, tmp_path)

    assert left_in(tmp_path) == []
