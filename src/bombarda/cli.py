# SPDX-License-Identifier: Apache-2.0
"""Command line of Bombarda: `run`, which is the default, `doctor` and `list`."""

from typing import Any, NoReturn

import typer
from typer.core import TyperGroup

# Exit code of a tool or configuration error (ADR-0024). The commands that are not implemented
# yet use it too, so that a CI job never passes on one of them (ADR-0032).
_EXIT_ERROR = 2

_HELP_OPTIONS = ("-h", "--help")

# One line for each paragraph: Typer keeps the line breaks of the source.
_HELP = "\n\n".join(
    (
        "Crash testing for Android apps.",
        "A session has two independent axes. Intensity: light (default, 3 minutes) or maxima "
        "(--maxima, 30 minutes). Navigation: an LLM (default, set its model with --model or "
        "BOMBARDA_MODEL) or blind (--blind, no LLM calls). All four combinations are valid.",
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


def _fail(message: str) -> NoReturn:
    typer.echo(f"Error: {message}", err=True)
    raise typer.Exit(_EXIT_ERROR)


def _not_implemented(command: str, backlog: str) -> NoReturn:
    _fail(f"`bombarda {command}` is not implemented yet (backlog {backlog}).")


@app.command()
def run() -> None:
    """Start a test session (the default command)."""
    _not_implemented("run", "M2-8")


@app.command()
def doctor() -> None:
    """Check the tools, permissions and LLM endpoint Bombarda needs."""
    _not_implemented("doctor", "M2-4")


@app.command("list")
def list_targets() -> None:
    """List the connected devices and their third-party apps."""
    _not_implemented("list", "M2-1 and M2-2")
