# SPDX-License-Identifier: Apache-2.0
"""What the tools answer about their version, and the version folders of the SDK (ADR-0038)."""

import re
from collections.abc import Iterable

_ADB = re.compile(
    r"^Android Debug Bridge version (\S+)(?:\s*^Version (\d+(?:\.\d+)*)\S*)?", re.MULTILINE
)
_AAPT2 = re.compile(r"Android Asset Packaging Tool \(aapt\) (\S+)")
# The line of `java -version` (spike S-10). `1.8.0_514` is Java 8: the number after `1.`.
_JAVA = re.compile(r'version "((\d{1,4})(?:\.(\d{1,4}))?[^"]*)"')
_RETRACE = re.compile(r"Retrace (\S+)")
_FOLDER = re.compile(r"(\d{1,9}(?:\.\d{1,9})*)(?:-(alpha|beta|rc)(\d{1,9}))?")
# A preview ranks below the release it prepares.
_STAGES = {"alpha": 0, "beta": 1, "rc": 2, None: 3}


def parse_adb_version(output: str) -> str | None:
    """`1.0.41 (37.0.3)`: the protocol version and, in brackets, that of platform-tools."""
    match = _ADB.search(output)
    if match is None:
        return None
    return match[1] if match[2] is None else f"{match[1]} ({match[2]})"


def parse_aapt2_version(output: str) -> str | None:
    match = _AAPT2.search(output)
    return None if match is None else match[1]


def parse_java_version(output: str) -> tuple[str, int] | None:
    """The version of `java -version` and its major number."""
    match = _JAVA.search(output)
    if match is None:
        return None
    first, second = int(match[2]), match[3]
    return match[1], int(second) if first == 1 and second is not None else first


def parse_retrace_version(output: str) -> str | None:
    """The version, which the first line of `retrace --version` holds."""
    lines = output.splitlines()
    match = _RETRACE.match(lines[0]) if lines else None
    return None if match is None else match[1]


def newest_first(names: Iterable[str]) -> list[str]:
    """The names that are versions, the highest first, compared as numbers."""
    versions: list[tuple[tuple[int, ...], int, int, str]] = []
    for name in names:
        match = _FOLDER.fullmatch(name)
        if match:
            numbers = tuple(int(number) for number in match[1].split("."))
            versions.append((numbers, _STAGES[match[2]], int(match[3] or 0), name))
    return [name for *_, name in sorted(versions, reverse=True)]
