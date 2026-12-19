# SPDX-License-Identifier: Apache-2.0
"""The questions of `run` on a terminal, with typed answers (ADR-0043 e)."""

import asyncio
from collections.abc import Sequence
from dataclasses import replace

import pytest

from bombarda.application.target_selection import SelectionFailed
from bombarda.cli.interactive import MAX_LINE, OVERLONG, OverlongLine, TerminalChooser
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from tests.fakes.cli import ScriptedLines
from tests.fakes.device import device_info

_DEVICES = (device_info("R5CT000000"), device_info("emulator-5554"))
_APPS = (
    InstalledApp(PackageName("com.example.Notes"), "1.0", 7),
    InstalledApp(PackageName("com.example.notes.widget"), None, None),
    InstalledApp(PackageName("org.sample.camera"), "2.1", None),
)
_DEVICE = DeviceId("R5CT000000")


def _app(*typed: str | OverlongLine | None, apps: Sequence[InstalledApp] = _APPS) -> str:
    chooser = TerminalChooser(lambda: ScriptedLines(*typed))
    return asyncio.run(chooser.choose_app(_DEVICE, apps)).value


@pytest.mark.parametrize(
    ("typed", "chosen"),
    [
        ("1", "com.example.Notes"),
        (" 3 ", "org.sample.camera"),
        ("com.example.Notes", "com.example.Notes"),
        ("CAMERA", "org.sample.camera"),
        ("widg", "com.example.notes.widget"),
    ],
    ids=["number", "padded", "exact", "filter-any-case", "filter"],
)
def test_an_app_is_chosen_by_number_or_by_name(typed: str, chosen: str) -> None:
    assert _app(typed) == chosen


def test_the_apps_are_listed_under_their_count_and_a_hint(
    capsys: pytest.CaptureFixture[str],
) -> None:
    _app("1")

    assert capsys.readouterr().out == (
        "3 third-party apps on R5CT000000: type part of a package name to filter.\n"
        "1) com.example.Notes         1.0 (7)\n"
        "2) com.example.notes.widget  -\n"
        "3) org.sample.camera         2.1\n"
        "App [1-3]: "
    )


def test_a_filter_that_matches_several_keeps_their_numbers(
    capsys: pytest.CaptureFixture[str],
) -> None:
    apps = (_APPS[2], *_APPS[:2])

    assert _app("notes", "3", apps=apps) == "com.example.notes.widget"

    shown = capsys.readouterr().out.split("App [1-3]: ")[1]
    assert shown == "2) com.example.Notes         1.0 (7)\n3) com.example.notes.widget  -\n"


@pytest.mark.parametrize(
    ("typed", "said"),
    [
        ("", "Type a number from 1 to 3, or part of a package name."),
        ("0", "Type a number from 1 to 3, or part of a package name."),
        ("4", "Type a number from 1 to 3, or part of a package name."),
        ("nothing", "No package name contains 'nothing'."),
        ("\x1b[2J", "No package name contains '\\x1b[2J'."),
        ("²", "No package name contains '²'."),
    ],
    ids=["empty", "zero", "too-high", "no-match", "escape", "not-a-digit"],
)
def test_an_answer_that_chooses_nothing_is_asked_again(
    typed: str, said: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _app(typed, "1") == "com.example.Notes"

    assert capsys.readouterr().out.endswith(f"App [1-3]: {said}\nApp [1-3]: ")


def test_one_app_is_still_asked_for(capsys: pytest.CaptureFixture[str]) -> None:
    assert _app("1", apps=_APPS[:1]) == "com.example.Notes"

    assert capsys.readouterr().out.startswith("1 third-party app on R5CT000000: ")


def test_a_version_name_stays_on_its_line(capsys: pytest.CaptureFixture[str]) -> None:
    odd = replace(_APPS[0], version_name="[bold]\x1b[31m\nrm")

    _app("1", apps=[odd])

    assert "\n1) com.example.Notes  [bold]\\x1b[31m\\nrm (7)\n" in capsys.readouterr().out


def test_the_end_of_the_input_makes_no_choice(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SelectionFailed, match="no choice made: the input ended"):
        _app(None)

    assert capsys.readouterr().out.endswith("App [1-3]: \n")


def test_a_device_is_chosen_by_number(capsys: pytest.CaptureFixture[str]) -> None:
    chooser = TerminalChooser(lambda: ScriptedLines("", "R5CT000000", "3", "2"))

    chosen = asyncio.run(chooser.choose_device(_DEVICES))

    assert chosen == DeviceId("emulator-5554")
    assert chooser.chose_device
    assert capsys.readouterr().out == (
        "1) R5CT000000: Fake, API 36, virtual, local\n"
        "2) emulator-5554: Fake, API 36, virtual, local\n"
        "Not listed? `bombarda list` and `bombarda doctor` say why a device is not ready.\n"
        + "Device [1-2]: Type a number from 1 to 2.\n" * 3
        + "Device [1-2]: "
    )


def test_the_end_of_the_input_chooses_no_device() -> None:
    chooser = TerminalChooser(lambda: ScriptedLines(None))

    with pytest.raises(SelectionFailed):
        asyncio.run(chooser.choose_device(_DEVICES))

    assert not chooser.chose_device


def test_the_terminal_is_opened_once_and_only_to_ask() -> None:
    opened: list[ScriptedLines] = []

    def open_lines() -> ScriptedLines:
        opened.append(ScriptedLines("1", "1"))
        return opened[-1]

    chooser = TerminalChooser(open_lines)
    assert opened == []

    async def ask() -> None:
        await chooser.choose_device(_DEVICES)
        await chooser.choose_app(_DEVICE, _APPS)

    asyncio.run(ask())

    assert len(opened) == 1


def test_a_line_that_was_too_long_is_refused_and_the_question_is_asked_again(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert _app(OVERLONG, "3") == "org.sample.camera"

    shown = capsys.readouterr().out.split("App [1-3]: ")
    assert f"That line is longer than {MAX_LINE} characters: type it again.\n" == shown[1]
    assert len(shown) == 3


def test_a_device_is_asked_again_after_a_line_that_was_too_long() -> None:
    chooser = TerminalChooser(lambda: ScriptedLines(OVERLONG, OVERLONG, "2"))

    assert asyncio.run(chooser.choose_device(_DEVICES)) == DeviceId("emulator-5554")
