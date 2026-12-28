# SPDX-License-Identifier: Apache-2.0
"""The Android driver installs from an `.apks` the splits of the device, on a real one (ADR-0059).

Opt-in: set `BOMBARDA_TEST_DEVICE` to the serial of a connected device or emulator
(CONTRIBUTING.md, section 7). Without it the module is skipped, as in CI.

It installs `fixtures/install-app/dist/app.apks` and uninstalls the test app when it ends. Nothing
else on the device is changed.
"""

# ruff: noqa: E402 - nothing of the adapter is imported when there is no device to run on

import os

import pytest

SERIAL = os.environ.get("BOMBARDA_TEST_DEVICE", "")
if not SERIAL:
    pytest.skip("BOMBARDA_TEST_DEVICE names no device", allow_module_level=True)

import asyncio
import contextlib
import subprocess
from datetime import datetime
from pathlib import Path

from bombarda.application.session.parameters import SessionParameters
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_result import CommandStatus
from bombarda.domain.commands import LaunchAppCommand, StopAppCommand
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.infrastructure.platforms.android.apk import ApkReader
from bombarda.infrastructure.platforms.android.apks import extract_apks, read_toc
from bombarda.infrastructure.platforms.android.detection import parse_getprop
from bombarda.infrastructure.platforms.android.device_spec import (
    DeviceSpec,
    parse_device_spec,
    property_density,
)
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.packages import parse_package_paths
from bombarda.infrastructure.platforms.android.sdk import find_aapt2
from bombarda.infrastructure.platforms.android.selection import select_apks
from bombarda.infrastructure.platforms.android.toc import Toc
from bombarda.infrastructure.platforms.android.transport.aapt2 import Aapt2Transport
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from bombarda.infrastructure.platforms.android.transport.logcat import LogcatTransport
from tests.fakes.embedded_adb import forbid_embedded_adb

APP = PackageName("dev.bombarda.testapp")
ARCHIVE = Path(__file__).resolve().parents[2] / "fixtures" / "install-app" / "dist" / "app.apks"
# The crash buffer is followed, not dumped: what it already holds arrives well within this.
CRASH_READ_SECONDS = 3.0

_FEATURE = "feature"
_ABIS = ("arm64_v8a", "armeabi_v7a", "x86_64")  # those the archive has, as split names spell them
_DENSITIES = ("ldpi", "mdpi", "tvdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi")


@pytest.fixture
def isolated_user_configuration() -> None:
    """Keep the real home: an adb server started here needs the adb key that devices trust."""


def _uninstall() -> None:
    """Remove the test app, which may not be there."""
    subprocess.run(["adb", "-s", SERIAL, "uninstall", APP.value], capture_output=True, check=False)


def _device_spec(transport: AdbTransport) -> DeviceSpec:
    """What the driver reads of the device, put together as it does."""
    properties = parse_getprop(transport.getprop(SERIAL))
    density = ""
    if property_density(properties) is None:
        density = transport.display_density(SERIAL)
    return parse_device_spec(properties, transport.device_config(SERIAL), density)


def _installed(transport: AdbTransport) -> list[str]:
    """The file names `pm path` gives for the test app."""
    paths = parse_package_paths(transport.package_paths(SERIAL, APP.value))
    return sorted(path.rpartition("/")[2] for path in paths)


def _device_names(members: list[str] | tuple[str, ...], folder: Path) -> list[str]:
    """The names the device gives to these APKs of the archive, by their manifests."""
    folder.mkdir()
    reader = ApkReader(Aapt2Transport())
    splits = (reader.read(file).split for file in extract_apks(ARCHIVE, members, folder))
    return sorted("base.apk" if split is None else f"split_{split}.apk" for split in splits)


def _every_member(toc: Toc) -> list[str]:
    return [apk.path for v in toc.variants for module in v.modules for apk in module.apks]


def _check_invariants(installed: list[str], spec: DeviceSpec) -> None:
    """What holds whatever the selector says."""
    assert len(installed) == len(set(installed))
    assert installed.count("base.apk") == 1
    assert f"split_{_FEATURE}.apk" in installed
    offered = [abi.replace("-", "_") for abi in spec.abis if abi.replace("-", "_") in _ABIS]
    assert offered, spec.abis
    for prefix in ("split_config.", f"split_{_FEATURE}.config."):
        configured = [n[len(prefix) : -len(".apk")] for n in installed if n.startswith(prefix)]
        assert [name for name in configured if name in _ABIS] == offered[:1], prefix
        assert len([name for name in configured if name in _DENSITIES]) <= 1, prefix


async def _crash_lines(transport: AdbTransport, since: datetime) -> list[str]:
    """The lines of the crash buffer that name the test app, from `since` on the device's clock."""
    stream = await LogcatTransport(transport).open_stream(SERIAL, "crash", since.timestamp())
    lines: list[str] = []
    try:
        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(CRASH_READ_SECONDS):
                async for line in stream.lines():
                    lines.append(line)
    finally:
        await stream.close()
    return [line for line in lines if APP.value in line]


@pytest.mark.asyncio
async def test_installs_the_splits_of_the_device_and_the_app_starts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    forbid_embedded_adb(monkeypatch)
    if find_aapt2() is None:
        pytest.fail("aapt2 was not found: set ANDROID_HOME or put aapt2 on PATH", pytrace=False)
    transport = AdbTransport()
    driver = AndroidDriver(transport)
    device = DeviceId(SERIAL)
    await driver.device_time(device)  # the server answers and so does the device

    if _installed(transport):
        print(f"{APP.value} was already installed: it is removed first")
    _uninstall()
    try:
        assert await driver.install(device, AppArtifact(ARCHIVE)) == APP

        spec = _device_spec(transport)
        print(
            f"device: SDK {spec.sdk}, ABIs {', '.join(spec.abis)}, {spec.density} dpi, "
            f"languages {', '.join(sorted(spec.languages))}"
        )
        installed = _installed(transport)
        print(f"installed: {', '.join(installed)}")
        toc = read_toc(ARCHIVE)
        assert installed == _device_names(select_apks(toc, spec), tmp_path / "selected")
        _check_invariants(installed, spec)
        assert set(installed) <= set(_device_names(_every_member(toc), tmp_path / "every"))

        since = await driver.device_time(device)
        launch = await driver.execute(device, APP, LaunchAppCommand(), {})
        assert launch.status is CommandStatus.DONE, launch.detail
        await asyncio.sleep(SessionParameters().settle_window)
        assert await driver.is_running(device, APP)
        assert await _crash_lines(transport, since) == []
    finally:
        try:
            await driver.execute(device, APP, StopAppCommand(), {})
        finally:
            _uninstall()
