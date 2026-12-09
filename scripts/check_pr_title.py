# SPDX-License-Identifier: Apache-2.0
"""Governance check: the pull request title is a valid Conventional Commits header.

The title becomes the squash commit header on `main` (CONTRIBUTING.md section 4 and 5): a
known type, an optional lowercase scope, an optional `!`, a description in lowercase with no
trailing period, and at most 72 characters.

Dependabot titles are exempt from the length limit only: its "update <package> requirement
from <range> to <range>" titles cannot be shortened by configuration. Every other rule still
applies to them. The exemption is decided by the login of the pull request author, which only
GitHub sets and which nobody else can take.

The title and the author are read from the PR_TITLE and PR_AUTHOR environment variables, so
that the workflow never interpolates untrusted text into a shell script.

Usage: PR_TITLE=<title> PR_AUTHOR=<login> python scripts/check_pr_title.py
"""

from __future__ import annotations

import os
import re
import sys

TYPES = ("feat", "fix", "docs", "refactor", "test", "chore", "ci", "build", "perf", "style")
MAX_LENGTH = 72
DEPENDABOT_LOGIN = "dependabot[bot]"

HEADER = re.compile(
    r"^(?P<type>[a-z]+)"
    r"(?:\((?P<scope>[a-z0-9][a-z0-9._/-]*)\))?"
    r"(?P<breaking>!)?"
    r": (?P<description>\S.*)$"
)


def find_problems(title: str, author: str = "") -> list[str]:
    """Return what is wrong with the title; an empty list means it is valid.

    The author is the login of the pull request author; only Dependabot skips the length limit.
    """
    if "\n" in title or "\r" in title:
        return ["the title must be a single line"]
    if title != title.strip():
        return ["the title must not start or end with whitespace"]
    match = HEADER.match(title)
    if match is None:
        return ["the title must look like `<type>(<optional scope>): <description>`"]

    problems: list[str] = []
    if match["type"] not in TYPES:
        problems.append(f"unknown type {match['type']!r}; use one of: {', '.join(TYPES)}")
    description = match["description"]
    if description[0].isupper():
        problems.append("the description must start with a lowercase letter")
    if description.endswith("."):
        problems.append("the description must not end with a period")
    if len(title) > MAX_LENGTH and author != DEPENDABOT_LOGIN:
        problems.append(f"the title has {len(title)} characters; the maximum is {MAX_LENGTH}")
    return problems


def main(environ: dict[str, str] | None = None) -> int:
    env = os.environ if environ is None else environ
    title = env.get("PR_TITLE")
    if title is None:
        print("PR_TITLE is not set", file=sys.stderr)
        return 2
    problems = find_problems(title, env.get("PR_AUTHOR", ""))
    for problem in problems:
        print(f"pull request title: {problem}", file=sys.stderr)
    if problems:
        print("See CONTRIBUTING.md, section 4.", file=sys.stderr)
        return 1
    print(f"Pull request title is valid ({len(title)} characters).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
