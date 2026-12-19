# SPDX-License-Identifier: Apache-2.0
"""The composition root: what `compose` assembles and how `run` goes through it (ADR-0036)."""

import os
import socket
import subprocess
import sys
from dataclasses import replace
from pathlib import Path
from typing import NoReturn

import pytest
from typer.testing import CliRunner

from bombarda.cli import app
from bombarda.cli.compose import DEFAULT_PLATFORMS, Platforms, compose, doctor_inputs
from bombarda.cli.flags import FlagError, RunFlags, RunOptions, validate_run_flags
from bombarda.config import FileConfig
from bombarda.domain.errors import PortError
from bombarda.domain.ports import PlatformFactory
from bombarda.infrastructure.platforms import PlatformSettings
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory
from tests.fakes.cli import use_platform
from tests.fakes.embedded_adb import forbid_embedded_adb
from tests.fakes.platform import FakePlatformFactory

_RUNNER = CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1", "BOMBARDA_MODEL": None})
_RUN = ["-p", "com.example.app", "--blind", "--seed", "42"]
_STUB = "Error: `bombarda run` is not implemented yet (backlog M3-8).\n"


def _options() -> RunOptions:
    return validate_run_flags(RunFlags(blind=True, package="com.example.app"))


def _refused(*args: object, **kwargs: object) -> NoReturn:
    raise AssertionError("composition connected or started a process")


def _forbid_device_contact(monkeypatch: pytest.MonkeyPatch) -> None:
    forbid_embedded_adb(monkeypatch)
    monkeypatch.setattr(socket.socket, "connect", _refused)
    monkeypatch.setattr(socket.socket, "connect_ex", _refused)
    monkeypatch.setattr(subprocess.Popen, "__init__", _refused)


@pytest.fixture(autouse=True)
def fake_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    """No device is connected, and the emulator is a fake one."""
    use_platform(monkeypatch, lambda _: FakePlatformFactory())


def _bombarda(*args: str, **environment: str) -> subprocess.CompletedProcess[str]:
    """Run the command line in a fresh interpreter, where nothing has been imported yet."""
    code = (
        "import sys\n"
        "from bombarda.cli import app\n"
        "try:\n"
        "    app()\n"
        "finally:\n"
        "    print('adbutils loaded:', 'adbutils' in sys.modules)"
    )
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        env=os.environ | {"COLUMNS": "200"} | environment,
        capture_output=True,
        text=True,
        check=False,
    )


# --- compose -----------------------------------------------------------------------------------


def test_android_is_the_only_platform() -> None:
    assert dict(DEFAULT_PLATFORMS) == {"android": AndroidPlatformFactory}


def test_the_platform_selects_the_factory() -> None:
    android, other = FakePlatformFactory(), FakePlatformFactory()
    platforms: Platforms = {"android": lambda _: android, "other": lambda _: other}

    assert compose(_options(), platforms).platform is android
    assert compose(replace(_options(), platform="other"), platforms).platform is other


def test_the_options_and_the_driver_are_passed_on() -> None:
    factory = FakePlatformFactory()
    options = _options()

    dependencies = compose(options, {"android": lambda _: factory})

    assert dependencies.options is options
    assert dependencies.driver is factory.driver
    assert dependencies.launcher is factory.launcher


def test_the_configured_avd_reaches_the_factory() -> None:
    given: list[PlatformSettings] = []

    def make_factory(settings: PlatformSettings) -> PlatformFactory:
        given.append(settings)
        return FakePlatformFactory()

    options = validate_run_flags(
        RunFlags(blind=True, package="com.example.app"), file_config=FileConfig(avd="Pixel")
    )

    compose(options, {"android": make_factory})

    assert given == [PlatformSettings(virtual_device="Pixel")]


def test_a_platform_without_a_factory_is_refused() -> None:
    with pytest.raises(FlagError, match="--platform 'android' is not supported yet"):
        compose(_options(), {})


@pytest.mark.real_android_adapters
def test_the_default_platform_is_assembled_without_device_contact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _forbid_device_contact(monkeypatch)

    dependencies = compose(_options())

    assert isinstance(dependencies.platform, AndroidPlatformFactory)
    assert isinstance(dependencies.driver, AndroidDriver)


@pytest.mark.real_android_adapters
def test_two_compositions_share_nothing() -> None:
    first, second = compose(_options()), compose(_options())

    assert first.platform is not second.platform
    assert first.driver is not second.driver


# --- run ---------------------------------------------------------------------------------------


def test_run_assembles_its_dependencies(monkeypatch: pytest.MonkeyPatch) -> None:
    made: list[FakePlatformFactory] = []

    def make_factory(settings: PlatformSettings) -> PlatformFactory:
        made.append(FakePlatformFactory())
        return made[-1]

    use_platform(monkeypatch, make_factory)

    result = _RUNNER.invoke(app, _RUN)

    assert result.exit_code == 2
    assert len(made) == 1
    assert "Target:     installed app com.example.app" in result.stdout
    assert result.stderr == f"no device is ready: starting an emulator\n{_STUB}"


def test_a_failed_assembly_is_one_line_and_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    def make_factory(settings: PlatformSettings) -> PlatformFactory:
        raise PortError("the adapter cannot be made")

    use_platform(monkeypatch, make_factory)

    result = _RUNNER.invoke(app, _RUN)

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr == "Error: the adapter cannot be made\n"


@pytest.mark.parametrize("args", [["--help"], ["run", "--help"]])
def test_help_does_not_load_the_adb_library(args: list[str]) -> None:
    result = _bombarda(*args)

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == "adbutils loaded: False"


def test_importing_the_command_line_does_not_load_the_adb_library() -> None:
    result = subprocess.run(
        [sys.executable, "-c", "import sys, bombarda.cli; print('adbutils' in sys.modules)"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout == "False\n"


def test_a_bad_adb_server_port_is_one_line_and_exits_2() -> None:
    result = _bombarda(*_RUN, ANDROID_ADB_SERVER_PORT="abc")

    assert result.returncode == 2
    (line,) = result.stderr.splitlines()
    assert line.startswith("Error: ANDROID_ADB_SERVER_PORT is not a port number: 'abc'; ")


def test_a_bad_adb_server_port_does_not_stop_the_help() -> None:
    result = _bombarda("--help", ANDROID_ADB_SERVER_PORT="abc")

    assert result.returncode == 0, result.stderr
    assert result.stderr == ""


# --- Permissions of the configuration file (M3-18) -----------------------------------------------


@pytest.mark.parametrize(
    ("mode", "expected"), [(0o600, 0o600), (0o640, 0o640), (0o644, 0o644), (0o400, 0o400)]
)
def test_doctor_reads_the_permission_bits_of_the_configuration_file(
    tmp_path: Path, mode: int, expected: int
) -> None:
    path = tmp_path / "config.toml"
    path.write_text("", encoding="utf-8")
    path.chmod(mode)

    state, _ = doctor_inputs(path)

    assert (state.found, state.mode) == (True, expected)


def test_a_missing_configuration_file_has_no_permission_bits(tmp_path: Path) -> None:
    state, _ = doctor_inputs(tmp_path / "absent.toml")

    assert (state.found, state.mode) == (False, None)
