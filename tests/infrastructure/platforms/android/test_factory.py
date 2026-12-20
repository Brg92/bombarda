# SPDX-License-Identifier: Apache-2.0
"""`AndroidPlatformFactory`: what it builds, without I/O, and when it loads `adbutils`."""

import importlib.abc
import os
import socket
import subprocess
import sys
from collections.abc import Sequence
from importlib.machinery import ModuleSpec
from types import ModuleType
from typing import NoReturn

import pytest

from bombarda.domain.errors import PortError
from bombarda.infrastructure.platforms import PlatformSettings
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.emulator import AndroidEmulatorLauncher
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory
from bombarda.infrastructure.platforms.android.sentinel import AndroidCrashSentinel
from bombarda.infrastructure.platforms.android.transport import adb as transport_adb
from bombarda.infrastructure.platforms.android.transport import emulator as transport_emulator
from tests.fakes.embedded_adb import forbid_embedded_adb
from tests.fakes.emulator_host import SDK, FakeEmulatorAdb, FakeEmulatorHost

pytestmark = pytest.mark.real_android_adapters  # built, never used on a device

_DRIVER_MODULE = "bombarda.infrastructure.platforms.android.driver"


def _refused(*args: object, **kwargs: object) -> NoReturn:
    raise AssertionError("making an adapter did I/O")


def _python(code: str, **environment: str) -> subprocess.CompletedProcess[str]:
    """Run `code` in a fresh interpreter, where nothing has been imported yet."""
    return subprocess.run(
        [sys.executable, "-c", code],
        env=os.environ | environment,
        capture_output=True,
        text=True,
        check=False,
    )


def test_makes_the_android_driver() -> None:
    assert isinstance(AndroidPlatformFactory().device_driver(), AndroidDriver)


def test_making_the_driver_opens_no_socket_and_starts_no_process(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The imports are done: importing `adbutils` probes IPv6 support on a socket (ADR-0036).
    forbid_embedded_adb(monkeypatch)
    monkeypatch.setattr(socket, "socket", _refused)
    monkeypatch.setattr(socket, "create_connection", _refused)
    monkeypatch.setattr(subprocess, "Popen", _refused)

    AndroidPlatformFactory().device_driver()
    AndroidPlatformFactory().emulator_launcher()
    AndroidPlatformFactory().crash_sentinel()


def test_makes_the_android_sentinel_on_the_transport_of_the_driver() -> None:
    factory = AndroidPlatformFactory()

    sentinel = factory.crash_sentinel()

    assert isinstance(sentinel, AndroidCrashSentinel)
    assert sentinel is factory.crash_sentinel()
    sources = sentinel._sources  # pyright: ignore
    assert sources._transport._adb is factory.device_driver()._transport  # pyright: ignore


def test_makes_the_android_launcher_on_the_transport_of_the_driver() -> None:
    factory = AndroidPlatformFactory()

    launcher = factory.emulator_launcher()

    assert isinstance(launcher, AndroidEmulatorLauncher)
    assert launcher._adb is factory.device_driver()._transport  # pyright: ignore


@pytest.mark.asyncio
async def test_the_launcher_gets_the_configured_avd(monkeypatch: pytest.MonkeyPatch) -> None:
    # A name that no AVD has stops the start before anything is launched.
    host = FakeEmulatorHost(avds="Pixel\n")
    monkeypatch.setattr(transport_emulator, "EmulatorTransport", lambda: host)
    monkeypatch.setattr(transport_adb, "AdbTransport", lambda: FakeEmulatorAdb(host))
    monkeypatch.setattr(os, "environ", {"ANDROID_HOME": SDK})
    factory = AndroidPlatformFactory(PlatformSettings(virtual_device="Watch"))

    with pytest.raises(PortError, match="configuration file names no AVD: 'Watch'"):
        await factory.emulator_launcher().start()

    assert not host.processes


def test_the_adb_libraries_are_loaded_only_when_an_adapter_is_made() -> None:
    result = _python(
        "import sys\n"
        "from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory\n"
        "factory = AndroidPlatformFactory()\n"
        "print('adbutils' in sys.modules)\n"
        "factory.device_driver()\n"
        "print('adbutils' in sys.modules)"
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["False", "True"]


@pytest.mark.parametrize("method", ["device_driver", "emulator_launcher", "crash_sentinel"])
@pytest.mark.parametrize("port", ["abc", "", "0", "99999"])
def test_a_bad_server_port_is_a_port_error_before_adbutils_is_loaded(
    method: str, port: str
) -> None:
    result = _python(
        "import sys\n"
        "from bombarda.domain.errors import PortError\n"
        "from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory\n"
        "try:\n"
        f"    AndroidPlatformFactory().{method}()\n"
        "except PortError as error:\n"
        "    print(error)\n"
        "print('adbutils' in sys.modules)",
        ANDROID_ADB_SERVER_PORT=port,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"ANDROID_ADB_SERVER_PORT is not a port number: {port!r}; "
        "set it to a port from 1 to 65535, or unset it",
        "False",
    ]


class _FailingImport(importlib.abc.MetaPathFinder):
    """Makes the import of one module raise, as `adbutils` does on a bad server port."""

    def find_spec(
        self, fullname: str, path: Sequence[str] | None, target: ModuleType | None = None
    ) -> ModuleSpec | None:
        if fullname == _DRIVER_MODULE:
            raise ValueError("scripted")
        return None


def test_a_failed_import_can_be_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = AndroidPlatformFactory()
    with monkeypatch.context() as patched:
        patched.delitem(sys.modules, _DRIVER_MODULE)
        patched.setattr(sys, "meta_path", [_FailingImport(), *sys.meta_path])
        with pytest.raises(PortError, match="scripted"):
            factory.device_driver()

    assert isinstance(factory.device_driver(), AndroidDriver)


def test_the_diagnostics_are_made_whatever_the_server_port_holds() -> None:
    result = _python(
        "import asyncio, sys\n"
        "from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory\n"
        "diagnostics = AndroidPlatformFactory().host_diagnostics()\n"
        "print(asyncio.run(diagnostics.adb_server()).problem)\n"
        "print('adbutils' in sys.modules)",
        ANDROID_ADB_SERVER_PORT="abc",
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "ANDROID_ADB_SERVER_PORT is not a port number: 'abc'",
        "False",
    ]
