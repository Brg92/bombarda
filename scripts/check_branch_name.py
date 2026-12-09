# SPDX-License-Identifier: Apache-2.0
"""Governance check: the branch name carries no tool-generated attribution.

Rejects names that spell out a co-author trailer or a "generated with/by" footer. The check is
generic on purpose: it does not name any tool, so no tool is named in the repository.

The name is read from the BRANCH_NAME environment variable, so that the workflow never
interpolates untrusted text into a shell script.

Usage: BRANCH_NAME=<branch> python scripts/check_branch_name.py
"""

from __future__ import annotations

import os
import re
import sys

SEPARATORS = r"[-_./ ]*"

FORBIDDEN_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            rf"(?<![a-z0-9])co{SEPARATORS}authored{SEPARATORS}by(?![a-z0-9])", re.IGNORECASE
        ),
        "co-author trailer",
    ),
    (
        re.compile(rf"(?<![a-z0-9])generated{SEPARATORS}(with|by)(?![a-z0-9])", re.IGNORECASE),
        '"generated with/by" footer',
    ),
)


def find_violations(branch: str) -> list[str]:
    """Return the kinds of attribution the branch name spells out."""
    return [reason for pattern, reason in FORBIDDEN_PATTERNS if pattern.search(branch)]


def main(environ: dict[str, str] | None = None) -> int:
    env = os.environ if environ is None else environ
    branch = env.get("BRANCH_NAME")
    if branch is None:
        print("BRANCH_NAME is not set", file=sys.stderr)
        return 2
    violations = find_violations(branch)
    for reason in violations:
        print(f"branch name: {reason} is not allowed: {branch}", file=sys.stderr)
    if violations:
        print("Rename the branch (git branch -m) and push it again.", file=sys.stderr)
        return 1
    print("Branch name is clean.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
