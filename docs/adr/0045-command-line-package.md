# ADR-0045 — The command line as a package

- **Status:** Accepted
- **Amended by:** ADR-0054
- **Date:** 2026-12-19
- **Originating open decision:** D-43

## Context
§7 of the specification draws the command line as one file, `cli.py`, holding the Typer entry point and the composition root. [ADR-0036](0036-composition-root-and-platform-factory.md) decision 1 kept the composition root in that file and turned down a module of its own under it, because nothing was gained yet.

At the end of Milestone 2, `cli.py` holds about 1,180 lines and seven concerns: the validation of the flags of `run` ([ADR-0032](0032-cli-flag-validation.md)), the composition root, what the commands print, the logging and the stop signals of a command ([ADR-0038](0038-list-emulator-start-and-signals.md)), the interactive choice of the device and the app ([ADR-0043](0043-interactive-target-selection.md)), and the commands themselves. The session loop of M3-8 is the next code to land in it.

## Options considered
1. **Shape of the command line:** (a) one file, as §7 draws it; (b) a package `bombarda.cli` with one module for each concern, the composition root in `bombarda.cli.compose`; (c) a package with the composition root left in its `__init__.py`. (a) keeps growing with every milestone; (c) keeps the largest part of the file where it is and still mixes it with the creation of the Typer application.
2. **Rules between the modules of the package:** (a) none yet; (b) a contract now, such as "only `compose` imports `bombarda.infrastructure`". (b) needs a new contract for a package that is still small.

## Decision
The command line is the package `bombarda.cli`, and its composition root is the module `bombarda.cli.compose` (options 1b and 2a).

- **Modules.** `flags` validates the flags of `run`; `compose` assembles the dependencies of each command and reads the settings it needs; `render` builds what the commands print; `log_setup` and `signals` run the asynchronous work of a command with its logging and its stop signals; `interactive` holds the terminal chooser; `commands` holds the Typer commands, which parse, compose, run and render. `__init__.py` creates the Typer application and registers the commands explicitly, in one place.
- **Public surface.** `__init__.py` exports `app` alone (`__all__ = ["app"]`), and the console script stays `bombarda = "bombarda.cli:app"`. The helpers that one module of the package uses from another have no leading underscore, so that strict type checking accepts the import, and are internal to the package: outside `bombarda.cli`, only the tests import them.
- **Direction.** `commands` imports the other modules, and none of them imports `commands` or `__init__.py`.
- **Behaviour.** No command, option, default, text, output or exit code changes.

## Consequences
- **Amends ADR-0036:** decision 1. Where ADR-0036, ADR-0038 and ADR-0043 say `cli.py`, they now mean the package `bombarda.cli`, and the composition root is `bombarda.cli.compose`. The one `asyncio.run` of each command stays in the package.
- **Deviates from §7 of the specification**, whose layout shows `cli.py` as a single file. The specification is not edited.
- The import contracts do not change: `bombarda.cli` is still the top layer of `layers`, which covers its modules, and no other contract names it.
- A test that replaces a name of the command line patches the module where the name is looked up, `bombarda.cli.commands` for most of them, and no longer `bombarda.cli`.
- Nothing yet stops a module of the package other than `compose` from importing the adapters. M3-8, or a later task, may add such a rule as a contract.
