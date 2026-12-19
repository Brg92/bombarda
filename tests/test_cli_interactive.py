# SPDX-License-Identifier: Apache-2.0
"""When `run` may ask the user, and what it refuses when it may not (ADR-0043)."""

import io
import sys

import pytest
from typer.testing import CliRunner

from bombarda import cli
from bombarda.cli import app
from bombarda.cli.flags import FlagError, RunFlags, validate_run_flags
from bombarda.infrastructure.platforms import PlatformSettings
from tests.fakes.cli import use_platform
from tests.fakes.platform import FakePlatformFactory

_RUNNER = CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1", "BOMBARDA_MODEL": None})
_REFUSED = (
    "no app given and this is not an interactive terminal: pass --package or --apk "
    "(see `bombarda list`)"
)

_is_interactive = cli._is_interactive  # pyright: ignore[reportPrivateUsage]


class _Stream(io.StringIO):
    def __init__(self, *, terminal: bool) -> None:
        super().__init__()
        self._terminal = terminal

    def isatty(self) -> bool:
        return self._terminal


@pytest.mark.parametrize(
    ("ci", "stdin", "stdout", "expected"),
    [
        (False, True, True, True),
        (True, True, True, False),
        (False, False, True, False),
        (False, True, False, False),
    ],
    ids=["terminal", "ci", "stdin-redirected", "stdout-redirected"],
)
def test_only_ci_and_the_two_terminals_decide(
    monkeypatch: pytest.MonkeyPatch, ci: bool, stdin: bool, stdout: bool, expected: bool
) -> None:
    monkeypatch.setattr(sys, "stdin", _Stream(terminal=stdin))
    monkeypatch.setattr(sys, "stdout", _Stream(terminal=stdout))

    assert _is_interactive(ci=ci) is expected


@pytest.mark.parametrize("gone", ["missing", "closed"])
def test_a_stream_that_is_gone_is_not_a_terminal(
    monkeypatch: pytest.MonkeyPatch, gone: str
) -> None:
    stream: io.StringIO | None = None
    if gone == "closed":
        stream = io.StringIO()
        stream.close()
    monkeypatch.setattr(sys, "stdin", stream)

    assert _is_interactive(ci=False) is False


def test_without_a_terminal_the_app_must_be_given() -> None:
    with pytest.raises(FlagError) as raised:
        validate_run_flags(RunFlags(blind=True), interactive=False)

    assert str(raised.value) == _REFUSED


@pytest.mark.parametrize("flags", [[], ["run"], ["-d", "R5CT000000"]], ids=["bare", "run", "-d"])
def test_a_run_without_a_target_outside_a_terminal_contacts_no_platform(
    monkeypatch: pytest.MonkeyPatch, flags: list[str]
) -> None:
    asked: list[PlatformSettings] = []

    def make_factory(settings: PlatformSettings) -> FakePlatformFactory:
        asked.append(settings)
        return FakePlatformFactory()

    use_platform(monkeypatch, make_factory)

    result = _RUNNER.invoke(app, [*flags, "--blind"])

    assert result.exit_code == 2
    assert result.stderr == f"Error: {_REFUSED}\n"
    assert result.stdout == ""
    assert asked == []


def test_ci_keeps_its_own_message() -> None:
    result = _RUNNER.invoke(app, ["--blind", "--ci"])

    assert result.exit_code == 2
    assert result.stderr == (
        "Error: --ci needs --apk or --package: the app cannot be chosen interactively\n"
    )
