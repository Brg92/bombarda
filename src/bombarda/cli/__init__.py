# SPDX-License-Identifier: Apache-2.0
"""Command line of Bombarda: `run`, which is the default, `doctor` and `list`.

This module creates the Typer application and registers the commands, and `main` is the entry
point of the console script and of `python -m bombarda` (ADR-0054). The modules of the package
hold the rest, and the composition root is `bombarda.cli.compose` (ADR-0045).
"""

import sys
import traceback
from typing import Any

import typer
from typer.core import TyperGroup

from bombarda.cli import commands

__all__ = ["app", "main"]

_HELP_OPTIONS = ("-h", "--help")

# One line for each paragraph: Typer keeps the line breaks of the source.
_HELP = "\n\n".join(
    (
        "Crash testing for Android apps.",
        "A session has two independent axes. Intensity: light (default, 3 minutes) or maxima "
        "(--maxima, 30 minutes). Navigation: an LLM (default, set its model with --model, "
        "BOMBARDA_MODEL or the configuration file) or blind (--blind, no LLM calls). All four "
        "combinations are valid.",
        "bombarda followed by flags, or by nothing, is bombarda run. "
        "See bombarda run --help for every flag.",
    )
)


class _RunByDefault(TyperGroup):
    """Reads `bombarda`, alone or followed by flags, as `bombarda run`."""

    # The context is typed `Any` because Typer exposes its class only in a private module.
    def parse_args(self, ctx: Any, args: list[str]) -> list[str]:
        if not args or (args[0].startswith("-") and args[0] not in _HELP_OPTIONS):
            args = ["run", *args]
        return super().parse_args(ctx, args)


app = typer.Typer(
    cls=_RunByDefault,
    help=_HELP,
    add_completion=False,
    context_settings={"help_option_names": list(_HELP_OPTIONS)},
    # Local variables in a traceback could hold API keys or credentials.
    pretty_exceptions_show_locals=False,
)

# The commands, in the order of `bombarda --help`.
app.command(help=commands.RUN_HELP)(commands.run)
app.command()(commands.doctor)
app.command("list")(commands.list_command)


_EXIT_UNEXPECTED = 2  # a tool error (ADR-0024); Python's own `1` would read as a finding


def main() -> None:
    """Run the application, and exit 2 when an unexpected exception ends it (ADR-0054).

    The traceback goes to standard error without local variables, which could hold keys or
    credentials. `typer.Exit`, `SystemExit`, `KeyboardInterrupt` and the signal codes of
    ADR-0038 are not `Exception`s the commands leave unhandled, so they pass through.
    """
    try:
        app()
    except Exception as error:
        traceback.print_exception(error, file=sys.stderr)
        raise SystemExit(_EXIT_UNEXPECTED) from None
