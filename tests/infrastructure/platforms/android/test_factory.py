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
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory
from tests.fakes.embedded_adb import forbid_embedded_adb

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


def test_the_adb_libraries_are_loaded_only_when_the_driver_is_made() -> None:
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


def test_a_server_port_that_is_not_a_number_is_a_port_error() -> None:
    result = _python(
        "from bombarda.domain.errors import PortError\n"
        "from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory\n"
        "try:\n"
        "    AndroidPlatformFactory().device_driver()\n"
        "except PortError as error:\n"
        "    print(error)",
        ANDROID_ADB_SERVER_PORT="abc",
    )

    assert result.returncode == 0, result.stderr
    (line,) = result.stdout.splitlines()
    assert line.startswith("adbutils cannot be loaded, check ANDROID_ADB_SERVER_PORT: ")
    assert "'abc'" in line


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
