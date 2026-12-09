# SPDX-License-Identifier: Apache-2.0
"""CI check: every Python source file starts with the project SPDX header.

The header is required by ADR-0002 and CONTRIBUTING.md. A shebang line may precede it.

Usage: python scripts/check_spdx_headers.py <directory-or-file>...
"""

from __future__ import annotations

import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

HEADER = "# SPDX-License-Identifier: Apache-2.0"
SUFFIXES = frozenset({".py", ".pyi"})
SKIPPED_DIRECTORIES = frozenset({"__pycache__", ".venv", ".git"})


def iter_sources(roots: Iterable[Path]) -> Iterator[Path]:
    """Yield the Python source files under the given files and directories, sorted."""
    for root in roots:
        if root.is_file():
            yield root
            continue
        for path in sorted(root.rglob("*")):
            if path.suffix not in SUFFIXES or not path.is_file():
                continue
            if SKIPPED_DIRECTORIES.intersection(path.relative_to(root).parts):
                continue
            yield path


def has_header(path: Path) -> bool:
    """Return True when the first line, or the first after a shebang, is the header."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if lines and lines[0].startswith("#!"):
        lines = lines[1:]
    return bool(lines) and lines[0].strip() == HEADER


def find_missing(roots: Iterable[Path]) -> list[Path]:
    """Return the source files that lack the header."""
    return [path for path in iter_sources(roots) if not has_header(path)]


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(f"usage: {argv[0]} <directory-or-file>...", file=sys.stderr)
        return 2
    roots = [Path(argument) for argument in argv[1:]]
    missing_roots = [root for root in roots if not root.exists()]
    for root in missing_roots:
        print(f"{root}: no such file or directory", file=sys.stderr)
    if missing_roots:
        return 2
    missing = find_missing(roots)
    for path in missing:
        print(f"{path}: missing the header '{HEADER}'", file=sys.stderr)
    if missing:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
