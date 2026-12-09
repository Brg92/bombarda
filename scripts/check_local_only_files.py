# SPDX-License-Identifier: Apache-2.0
"""Governance check: no local-only tool configuration file is tracked by git.

The forbidden paths are not written in the repository. They come from the LOCAL_ONLY_PATHS
environment variable, fed by the repository variable of the same name: one pattern per line,
blank lines and lines starting with `#` ignored. When it is empty the check is skipped with a
warning.

Pattern syntax (matched against the paths reported by `git ls-files`):
- a pattern without a slash matches a file or directory of that name at any depth;
- a pattern with a slash is matched from the repository root, and a leading slash is ignored;
- a match on a directory covers everything below it, and a trailing slash is ignored;
- `*`, `?` and `[...]` are shell wildcards, and `*` also matches `/`.

Usage: LOCAL_ONLY_PATHS=<patterns> python scripts/check_local_only_files.py
"""

from __future__ import annotations

import fnmatch
import os
import subprocess
import sys
from collections.abc import Iterable


def parse_patterns(raw: str) -> list[str]:
    """Split the variable into patterns, dropping blanks and comments."""
    lines = (line.strip() for line in raw.splitlines())
    return [line for line in lines if line and not line.startswith("#")]


def matches(pattern: str, path: str) -> bool:
    """Return True when the tracked path is covered by the pattern."""
    pattern = pattern.strip().lstrip("/").rstrip("/")
    if not pattern:
        return False
    parts = path.split("/")
    if "/" not in pattern:
        return any(fnmatch.fnmatchcase(part, pattern) for part in parts)
    return any(
        fnmatch.fnmatchcase("/".join(parts[:depth]), pattern) for depth in range(1, len(parts) + 1)
    )


def find_tracked(patterns: Iterable[str], paths: Iterable[str]) -> list[str]:
    """Return the paths covered by at least one pattern, in order."""
    compiled = list(patterns)
    return [path for path in paths if any(matches(pattern, path) for pattern in compiled)]


def tracked_files() -> list[str]:
    """List the files tracked by git in the repository of the working directory.

    GIT_DIR, GIT_INDEX_FILE and the other GIT_* variables, as set by git hooks and
    `git rebase --exec`, would redirect the command elsewhere, so none is passed on.
    """
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    output = subprocess.run(
        ["git", "ls-files", "-z"], check=True, capture_output=True, text=True, env=env
    ).stdout
    return [path for path in output.split("\0") if path]


def main(environ: dict[str, str] | None = None) -> int:
    env = os.environ if environ is None else environ
    patterns = parse_patterns(env.get("LOCAL_ONLY_PATHS", ""))
    if not patterns:
        print(
            "::warning title=Local-only files::The LOCAL_ONLY_PATHS repository variable is "
            "empty; the local-only files check was skipped."
        )
        return 0
    offenders = find_tracked(patterns, tracked_files())
    for path in offenders:
        print(f"::error file={path}::tracked local-only file: {path}", file=sys.stderr)
    if offenders:
        print(
            f"{len(offenders)} local-only file(s) are tracked. "
            "Remove them from the repository (git rm --cached) and keep them local.",
            file=sys.stderr,
        )
        return 1
    print(f"No tracked file matches the {len(patterns)} local-only pattern(s).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
