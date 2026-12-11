# SPDX-License-Identifier: Apache-2.0
"""A bad `ANDROID_ADB_SERVER_PORT` in `run` and `list`, over the real factory (ADR-0042).

The factory refuses the value before it builds anything. In case it did not, no adapter could
connect or start a process.
"""

import socket
import subprocess
from typing import NoReturn

import pytest
from typer.testing import CliRunner

from bombarda.cli import app
from bombarda.infrastructure.platforms.android.transport import adb as transport_adb

pytestmark = pytest.mark.real_android_adapters  # refused before it is built

_RUNNER = CliRunner(env={"COLUMNS": "200", "BOMBARDA_MODEL": None, "NO_COLOR": None})


def _refused(*args: object, **kwargs: object) -> NoReturn:
    raise AssertionError("an adapter was made, connected or started a process")


@pytest.fixture(autouse=True)
def no_device_contact(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transport_adb, "AdbTransport", _refused)
    monkeypatch.setattr(socket.socket, "connect", _refused)
    monkeypatch.setattr(subprocess.Popen, "__init__", _refused)


@pytest.mark.parametrize("port", ["0", "65536", "99999", "-1", "abc", "", "  "])
@pytest.mark.parametrize(
    "arguments", [["list"], ["--blind", "-p", "com.example.app"]], ids=["list", "run"]
)
def test_is_one_line_and_exits_2(arguments: list[str], port: str) -> None:
    result = _RUNNER.invoke(app, arguments, env={"ANDROID_ADB_SERVER_PORT": port})

    assert result.exit_code == 2, result.output
    assert result.stdout == ""
    assert result.stderr == (
        f"Error: ANDROID_ADB_SERVER_PORT is not a port number: {port!r}; "
        "set it to a port from 1 to 65535, or unset it\n"
    )
