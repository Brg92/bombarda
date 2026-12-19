# ADR-0054 — Exit code of unexpected errors

- **Status:** Accepted
- **Date:** 2026-12-19
- **Originating open decision:** D-52

## Context
[ADR-0024](0024-session-end-rules-and-exit-codes.md) reads exit code `1` as "findings" (at least one crash or ANR) and `2` as "tool or configuration error", so that a CI job can tell a failed run from a bug in the tool. An exception that no command catches does not follow that rule today: the console script is `bombarda = "bombarda.cli:app"`, Typer re-raises the exception, and Python's default exit status for an uncaught exception is `1`. A bug in Bombarda would then look like a crash found in the app under test, and a `--ci` job would report a finding that does not exist.

The command line is a package since [ADR-0045](0045-command-line-package.md), which keeps the console script on `bombarda.cli:app`. Typer already prints a traceback for an uncaught exception, without local variables (`pretty_exceptions_show_locals=False`, because variables could hold keys or credentials). The exit codes of [ADR-0038](0038-list-emulator-start-and-signals.md) (`128 + n` for a signal, `130` for Ctrl-C) are produced by the commands themselves, as `typer.Exit` or `SystemExit`, and must not change.

## Options considered
1. **A wrapper entry point that prints the traceback and exits `2`** — the console script points to `bombarda.cli:main`, which runs the application and maps only an unexpected `Exception` to `2`; a bug report keeps its traceback. `python -m bombarda` gets the same behaviour through a `__main__` module. Cost: a traceback is noisy for a user.
2. **A wrapper that prints one escaped line and exits `2`, with a debug flag for the traceback** — quiet for users; a bug report needs the flag, and a failure in CI usually cannot be reproduced with it.
3. **Leave exit `1` and document it** — nothing to build; a CI job cannot tell a tool bug from a finding, which the ADR-0024 table exists to prevent.

## Decision
Option 1.

- `bombarda.cli.main` runs the Typer application. An exception that is an instance of `Exception` and reaches it is reported with its traceback, written by `main` to standard error with the `traceback` module and without local variables, and the process exits with code `2`.
- Everything else passes through untouched: `typer.Exit` and `SystemExit` codes, `KeyboardInterrupt` (`130`) and the `128 + n` codes of signals ([ADR-0038](0038-list-emulator-start-and-signals.md)), and the usage errors Click reports itself (`2`).
- The console script is `bombarda = "bombarda.cli:main"`, and `src/bombarda/__main__.py` calls `main`, so `python -m bombarda` and `bombarda` behave the same. `bombarda.cli:app` stays the public Typer application (`__all__ = ["app"]`) for the tests and for tools that embed it.
- No flag, text or code of any command changes.

## Consequences
- **Amends ADR-0045:** the console script is `bombarda.cli:main`, not `bombarda.cli:app`; `__init__.py` exports `app` and `main`.
- **Completes ADR-0024:** `2` is also what an unexpected error exits with. The backlog line M6-7 already says this work moved to M3-18.
- A CI job can treat `1` as findings and `2` as "not a verdict, look at the tool", whatever the cause.
- The traceback of an unexpected error is printed raw: its text can carry outside data (a path, a device answer). It goes to standard error only and is the debugging aid of the report; the one-line escaping of M3-18 applies to the messages Bombarda writes itself, not to a traceback.
- `is_bombarda_command` ([M3-18](../02-backlog.md)) must keep recognising `python -m bombarda`, which now has a `__main__` module of its own.
- A test of the entry point checks that `main` returns `2` for an unexpected exception and leaves every other exit code as it was.
