# SPDX-License-Identifier: Apache-2.0
"""The devices on USB that cannot be opened, over sysfs trees made for the test (ADR-0044)."""

import os
from pathlib import Path

import pytest

from bombarda.domain.diagnostics import NO_USB_ACCESS, AdbDeviceState
from bombarda.infrastructure.platforms.android.diagnostics import AndroidDiagnostics
from bombarda.infrastructure.platforms.android.transport.tools import ToolTransport
from bombarda.infrastructure.platforms.android.usb import blocked_devices
from tests.fakes.adb_transport import FakeAdbTransport
from tests.fakes.host_tools import FakeMachine

_ADB = ("ff", "42", "01")

pytestmark = pytest.mark.skipif(os.geteuid() == 0, reason="root may open every file")


class Tree:
    def __init__(self, root: Path) -> None:
        self.sysfs = root / "sys"
        self.nodes = root / "dev"
        self.sysfs.mkdir()
        self.nodes.mkdir()

    def device(
        self,
        name: str,
        *,
        address: int,
        interfaces: tuple[tuple[str, str, str], ...] = (_ADB,),
        mode: int = 0o000,
        serial: str | None = "SERIAL1",
    ) -> None:
        folder = self.sysfs / name
        folder.mkdir()
        (folder / "busnum").write_text("1\n")
        (folder / "devnum").write_text(f"{address}\n")
        if serial is not None:
            (folder / "serial").write_text(f"{serial}\n")
        for number, codes in enumerate(interfaces):
            interface = self.sysfs / f"{name}:1.{number}"
            interface.mkdir()
            files = ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol")
            for file, code in zip(files, codes, strict=True):
                (interface / file).write_text(f"{code}\n")
        node = self.nodes / "001" / f"{address:03d}"
        node.parent.mkdir(exist_ok=True)
        node.write_text("")
        node.chmod(mode)

    def blocked(self) -> tuple[AdbDeviceState, ...]:
        return blocked_devices(ToolTransport(), str(self.sysfs), str(self.nodes))


@pytest.fixture
def tree(tmp_path: Path) -> Tree:
    return Tree(tmp_path)


@pytest.mark.parametrize("mode", [0o000, 0o400, 0o200])
def test_finds_an_adb_device_that_cannot_be_read_and_written(tree: Tree, mode: int) -> None:
    tree.device("1-1", address=27, mode=mode)

    assert tree.blocked() == (AdbDeviceState("SERIAL1", NO_USB_ACCESS),)


def test_leaves_out_a_device_that_can_be_opened(tree: Tree) -> None:
    tree.device("1-1", address=27, mode=0o600)

    assert tree.blocked() == ()


@pytest.mark.parametrize(
    "codes",
    [("ff", "42", "03"), ("ff", "ff", "00"), ("08", "06", "50")],
    ids=["fastboot", "vendor", "storage"],
)
def test_leaves_out_a_device_without_an_adb_interface(
    tree: Tree, codes: tuple[str, str, str]
) -> None:
    tree.device("1-1", address=27, interfaces=(codes,))

    assert tree.blocked() == ()


def test_lists_a_device_once_and_names_one_without_a_serial(tree: Tree) -> None:
    tree.device("1-1", address=27, interfaces=(("ff", "ff", "00"), _ADB, _ADB))
    tree.device("1-2.4", address=3, serial=None)

    assert tree.blocked() == (
        AdbDeviceState("SERIAL1", NO_USB_ACCESS),
        AdbDeviceState("????????????", NO_USB_ACCESS),
    )


def test_skips_a_device_that_cannot_be_located(tree: Tree) -> None:
    tree.device("1-1", address=27)
    (tree.sysfs / "1-1" / "devnum").write_text("gone\n")
    tree.device("1-2", address=28)
    (tree.nodes / "001" / "028").unlink()

    assert tree.blocked() == ()


def test_finds_nothing_without_sysfs(tmp_path: Path) -> None:
    assert blocked_devices(ToolTransport(), str(tmp_path / "none"), str(tmp_path)) == ()


def _diagnostics(tree: Tree, **environ: str) -> AndroidDiagnostics:
    return AndroidDiagnostics(
        ToolTransport(),
        FakeMachine(),
        FakeAdbTransport,
        environ,
        usb=(str(tree.sysfs), str(tree.nodes)),
    )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("environ", "found"),
    [
        ({}, 1),
        ({"ANDROID_ADB_SERVER_HOST": "localhost"}, 1),
        ({"ANDROID_ADB_SERVER_HOST": "adb.example.test"}, 0),
    ],
    ids=["default", "this host", "another host"],
)
async def test_looks_at_the_usb_of_this_host_only_for_a_server_on_it(
    tree: Tree, environ: dict[str, str], found: int
) -> None:
    tree.device("1-1", address=27)

    assert len(await _diagnostics(tree, **environ).usb_devices_without_access()) == found
