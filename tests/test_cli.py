# SPDX-License-Identifier: Apache-2.0
"""The command structure: `run` as the default command, `doctor`, `list` and their help."""

import re
from importlib import metadata

import pytest
from typer.testing import CliRunner, Result

from bombarda.cli import app
from tests.fakes.cli import use_platform
from tests.fakes.platform import FakePlatformFactory

# Typer styles its help when it runs under GitHub Actions: drop the escape codes, and keep the
# lines wide enough that no phrase is wrapped.
_ANSI = re.compile(r"\x1b\[[0-9;]*m")
_RUNNER = CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1", "BOMBARDA_MODEL": None})


@pytest.fixture(autouse=True)
def fake_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    """No device is connected, and the emulator is a fake one."""
    use_platform(monkeypatch, lambda _: FakePlatformFactory())


def _invoke(*args: str) -> Result:
    return _RUNNER.invoke(app, list(args))


def _plain(text: str) -> str:
    return " ".join(_ANSI.sub("", text).split())


def test_the_console_script_is_the_typer_app() -> None:
    (script,) = metadata.entry_points(group="console_scripts", name="bombarda")

    assert script.load() is app


@pytest.mark.parametrize("args", [["--blind"], ["run", "--blind"]])
def test_run_is_not_implemented_yet(args: list[str]) -> None:
    result = _invoke(*args)

    assert result.exit_code == 2
    assert "`bombarda run` is not implemented yet (backlog M3-8)." in result.stderr


def test_doctor_is_not_implemented_yet() -> None:
    result = _invoke("doctor")

    assert result.exit_code == 2
    assert "`bombarda doctor` is not implemented yet (backlog M2-4)." in result.stderr


@pytest.mark.parametrize("help_option", ["--help", "-h"])
def test_program_help_lists_the_commands_and_both_axes(help_option: str) -> None:
    result = _invoke(help_option)

    text = _plain(result.output)
    assert result.exit_code == 0
    for phrase in ("run", "doctor", "list", "two independent axes", "Intensity", "Navigation"):
        assert phrase in text
    assert "--maxima" in text
    assert "--blind" in text


@pytest.mark.parametrize("command", ["run", "doctor", "list"])
def test_each_command_has_its_own_help(command: str) -> None:
    result = _invoke(command, "--help")

    assert result.exit_code == 0
    assert f"{command} [OPTIONS]" in _plain(result.output)


def test_an_unknown_command_is_refused() -> None:
    result = _invoke("docter")

    assert result.exit_code == 2
    assert "No such command" in _plain(result.stderr)
