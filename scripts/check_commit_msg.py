# SPDX-License-Identifier: Apache-2.0
"""Reject tool-generated attribution in commit messages and pull request text.

Rejects co-author trailers and "generated with/by" footers (ADR-0017, ADR-0019). Used as the
commit-msg hook and by the governance workflow.

Usage: python scripts/check_commit_msg.py [--verbatim] <message-file>

By default the text is an editor buffer: lines starting with `#` and everything after the
scissors line are git comments and are skipped. With --verbatim, the text is checked as is;
use it for stored commit messages and for pull request titles and bodies, where a line that
starts with `#` is content (a Markdown heading, for example).
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

FORBIDDEN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"^\s*co-authored-by\s*:", re.IGNORECASE), "co-author trailer"),
    (
        re.compile(r"^[^a-z0-9]*generated\s+(with|by)\b", re.IGNORECASE),
        '"generated with/by" footer',
    ),
)

SCISSORS = "# ------------------------ >8 ------------------------"


def find_violations(message: str, *, verbatim: bool = False) -> list[tuple[int, str, str]]:
    """Return (line number, reason, line) for every forbidden line in the message."""
    violations: list[tuple[int, str, str]] = []
    for number, line in enumerate(message.splitlines(), start=1):
        if not verbatim:
            if line.startswith(SCISSORS):
                break
            if line.startswith("#"):
                continue
        for pattern, reason in FORBIDDEN_PATTERNS:
            if pattern.search(line):
                violations.append((number, reason, line))
    return violations


def main(argv: list[str]) -> int:
    arguments = argv[1:]
    verbatim = "--verbatim" in arguments
    if verbatim:
        arguments.remove("--verbatim")
    if len(arguments) != 1:
        print(f"usage: {argv[0]} [--verbatim] <commit-message-file>", file=sys.stderr)
        return 2
    message = Path(arguments[0]).read_text(encoding="utf-8")
    violations = find_violations(message, verbatim=verbatim)
    for number, reason, line in violations:
        print(
            f"line {number}: {reason} is not allowed: {line.strip()}",
            file=sys.stderr,
        )
    if violations:
        print("Remove the tool-generated attribution.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
