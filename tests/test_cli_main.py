# SPDX-License-Identifier: Apache-2.0
"""The entry point: unexpected exceptions exit 2, everything else keeps its code (ADR-0054)."""

import runpy
import sys
from collections.abc import Callable

import pytest
import typer

import bombarda.cli
from bombarda.cli import main


def _run(monkeypatch: pytest.MonkeyPatch, effect: Callable[[], None]) -> None:
    monkeypatch.setattr(bombarda.cli, "app", effect)
    main()


def _boom() -> None:
    secret = "hunter2"  # a local variable the traceback must not show
    assert secret
    raise RuntimeError("the bug")


def test_an_unexpected_exception_exits_2_with_its_traceback_on_stderr(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as raised:
        _run(monkeypatch, _boom)

    assert raised.value.code == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("Traceback (most recent call last):")
    assert "RuntimeError: the bug" in captured.err
    assert "in _boom" in captured.err
    assert "hunter2" not in captured.err


def test_the_traceback_names_the_cause_too(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def chained() -> None:
        try:
            raise KeyError("inner")
        except KeyError as error:
            raise ValueError("outer") from error

    with pytest.raises(SystemExit):
        _run(monkeypatch, chained)

    assert "KeyError: 'inner'" in capsys.readouterr().err


def _typer_app(effect: Callable[[], None]) -> typer.Typer:
    """A real Typer application whose only command runs `effect`, as Click runs a command."""
    application = typer.Typer()
    application.command()(effect)
    return application


@pytest.mark.parametrize("code", [0, 1, 2, 3, 129, 130, 143])
def test_a_typer_exit_keeps_its_code(monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    def leave() -> None:
        raise typer.Exit(code)

    monkeypatch.setattr(sys, "argv", ["bombarda"])
    monkeypatch.setattr(bombarda.cli, "app", _typer_app(leave))

    with pytest.raises(SystemExit) as raised:
        main()

    assert raised.value.code == code


def test_an_unexpected_exception_in_a_typer_command_exits_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["bombarda"])
    monkeypatch.setattr(bombarda.cli, "app", _typer_app(_boom))

    with pytest.raises(SystemExit) as raised:
        main()

    assert raised.value.code == 2
    assert "RuntimeError: the bug" in capsys.readouterr().err


@pytest.mark.parametrize("code", [0, 1, 4, 130, "message", None])
def test_a_system_exit_keeps_its_code(
    monkeypatch: pytest.MonkeyPatch, code: int | str | None
) -> None:
    def leave() -> None:
        raise SystemExit(code)

    with pytest.raises(SystemExit) as raised:
        _run(monkeypatch, leave)

    assert raised.value.code == code


# The commands turn Ctrl-C into exit 130 themselves (ADR-0038); `main` adds nothing to it.
def test_a_keyboard_interrupt_is_not_turned_into_an_error(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def interrupt() -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        _run(monkeypatch, interrupt)

    assert capsys.readouterr().err == ""


def test_a_run_that_ends_normally_returns(monkeypatch: pytest.MonkeyPatch) -> None:
    _run(monkeypatch, lambda: None)


def test_a_real_command_line_error_keeps_the_exit_code_of_click(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(sys, "argv", ["bombarda", "--no-such-flag"])

    with pytest.raises(SystemExit) as raised:
        main()

    assert raised.value.code == 2
    assert "Traceback" not in capsys.readouterr().err


def test_python_m_bombarda_runs_main(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(bombarda.cli, "main", lambda: called.append("main"))

    runpy.run_module("bombarda", run_name="__main__")

    assert called == ["main"]


def test_importing_the_module_runs_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    called: list[str] = []
    monkeypatch.setattr(bombarda.cli, "main", lambda: called.append("main"))

    runpy.run_module("bombarda.__main__", run_name="bombarda.__main__")

    assert called == []
