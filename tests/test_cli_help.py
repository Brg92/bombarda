# SPDX-License-Identifier: Apache-2.0
"""The help of the command line: one line for each paragraph, which the terminal wraps."""

from collections.abc import Iterator

import pytest
import typer
from typer.core import TyperCommand, TyperGroup

from bombarda.cli import app

# Click prints a paragraph that starts with this marker as it is written, line breaks included.
_KEEP_AS_WRITTEN = "\b"


def _helps(command: TyperCommand | TyperGroup, path: str) -> Iterator[tuple[str, str]]:
    """The help of `command`, of each of its options and of each of its subcommands."""
    for text in (command.help, command.short_help):
        if text:
            yield path, text
    for parameter in command.params:
        text = getattr(parameter, "help", None)
        if isinstance(text, str) and text:
            yield f"{path} {parameter.opts[0]}", text
    if isinstance(command, TyperGroup):
        for name, subcommand in command.commands.items():
            assert isinstance(subcommand, TyperCommand | TyperGroup)
            yield from _helps(subcommand, f"{path} {name}")


def _all_helps() -> list[tuple[str, str]]:
    root = typer.main.get_command(app)
    assert isinstance(root, TyperGroup)
    return list(_helps(root, "bombarda"))


_ALL_HELPS = _all_helps()


def test_every_command_has_its_help_checked() -> None:
    commands = {where for where, _ in _ALL_HELPS if " -" not in where}

    assert commands == {"bombarda", "bombarda run", "bombarda doctor", "bombarda list"}


@pytest.mark.parametrize(("where", "text"), _ALL_HELPS, ids=[where for where, _ in _ALL_HELPS])
def test_a_help_paragraph_holds_no_line_break(where: str, text: str) -> None:
    broken = [
        paragraph
        for paragraph in text.strip().split("\n\n")
        if "\n" in paragraph and not paragraph.startswith(_KEEP_AS_WRITTEN)
    ]

    assert broken == [], f"{where}: a paragraph is wrapped by hand"
