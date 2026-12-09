# SPDX-License-Identifier: Apache-2.0
"""commit-msg hook: reject tool-generated attribution in commit messages.

Rejects co-author trailers and "generated with/by" footers (ADR-0017, ADR-0019).

Usage: python scripts/check_commit_msg.py <commit-message-file>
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


def find_violations(message: str) -> list[tuple[int, str, str]]:
    """Return (line number, reason, line) for every forbidden line in the message."""
    violations: list[tuple[int, str, str]] = []
    for number, line in enumerate(message.splitlines(), start=1):
        if line.startswith(SCISSORS):
            break
        if line.startswith("#"):
            continue
        for pattern, reason in FORBIDDEN_PATTERNS:
            if pattern.search(line):
                violations.append((number, reason, line))
    return violations


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {argv[0]} <commit-message-file>", file=sys.stderr)
        return 2
    message = Path(argv[1]).read_text(encoding="utf-8")
    violations = find_violations(message)
    for number, reason, line in violations:
        print(
            f"commit message line {number}: {reason} is not allowed: {line.strip()}",
            file=sys.stderr,
        )
    if violations:
        print("Remove tool-generated attribution from the commit message.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
