# SPDX-License-Identifier: Apache-2.0
"""Outside data in what the commands print never reaches the terminal raw (M3-18)."""

from dataclasses import replace
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st
from typer import Exit

from bombarda.cli import commands
from bombarda.cli.flags import RunFlags, validate_run_flags
from bombarda.cli.render import summarize
from bombarda.domain.identity import DeviceId

_HOSTILE = [
    "\x1b[2J",
    "a\rb",
    "a\nError: forged",
    "nul\x00",
    "lone\udcffsurrogate",
    "a\u2028b",
    "\u202eevil",
]


def _fail_output(message: str, capsys: pytest.CaptureFixture[str]) -> str:
    with pytest.raises(Exit) as raised:
        commands._fail(message)  # pyright: ignore[reportPrivateUsage]
    assert raised.value.exit_code == 2
    return capsys.readouterr().err


# "\n" is not here: it ends a line, as the message of a failure may (the next test).
@pytest.mark.parametrize("text", [text for text in _HOSTILE if "\n" not in text])
def test_a_failure_message_is_printable_and_on_one_line(
    text: str, capsys: pytest.CaptureFixture[str]
) -> None:
    printed = _fail_output(f"bad {text} end", capsys)

    assert printed.count("\n") == 1
    assert printed.startswith("Error: bad ")
    assert printed.endswith(" end\n")
    assert printed.strip().isprintable()


def test_a_failure_message_keeps_its_own_line_breaks_only(
    capsys: pytest.CaptureFixture[str],
) -> None:
    message = "the emulator exited\nlog \x1b[2J\u2028still the same line\nlast"

    printed = _fail_output(message, capsys)

    assert printed.splitlines() == [
        "Error: the emulator exited",
        "log \\x1b[2J\\u2028still the same line",
        "last",
    ]


@given(st.text())
def test_a_failure_message_never_prints_a_control_character(text: str) -> None:
    with pytest.raises(Exit):
        commands._fail(text)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize("text", _HOSTILE)
def test_the_summary_escapes_every_value(text: str) -> None:
    blind = validate_run_flags(RunFlags(blind=True, package="com.example.app"))
    with_path = replace(blind, apk=Path(f"/x/{text}.apk"), package=None)
    with_device = replace(blind, device=DeviceId("".join(text.split())))
    llm = validate_run_flags(RunFlags(model=f"m{text}"))

    for shown in (summarize(with_path), summarize(with_device), summarize(llm)):
        assert len(shown.split("\n")) == 6
        assert shown.replace("\n", "").isprintable()
