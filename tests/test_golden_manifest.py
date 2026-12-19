# SPDX-License-Identifier: Apache-2.0
"""The golden corpus and its manifest list the same files (ADR-0019).

This module lives outside `tests/golden/`: pytest ignores that directory (`--ignore` in
`addopts`), which holds recorded device output rather than tests.
"""

from __future__ import annotations

import tomllib
from collections import Counter
from pathlib import Path

GOLDEN = Path(__file__).parent / "golden"
ANDROID = GOLDEN / "android"
MANIFEST = ANDROID / "MANIFEST.toml"
MAX_BYTES = 1_000_000


def _entries() -> list[dict[str, str]]:
    with MANIFEST.open("rb") as stream:
        return tomllib.load(stream)["file"]


def _listed_paths() -> list[str]:
    return [entry["path"] for entry in _entries()]


def test_manifest_and_directory_list_the_same_files() -> None:
    listed = set(_listed_paths())
    on_disk = {
        path.relative_to(ANDROID).as_posix()
        for path in ANDROID.rglob("*")
        if path.is_file() and path != MANIFEST
    }
    assert sorted(listed - on_disk) == [], "listed in the manifest but missing on disk"
    assert sorted(on_disk - listed) == [], "on disk but not listed in the manifest"


def test_no_file_is_listed_twice() -> None:
    assert [path for path, count in Counter(_listed_paths()).items() if count > 1] == []


def test_every_file_names_one_spike_or_one_task() -> None:
    both_or_none = [
        entry["path"] for entry in _entries() if ("spike" in entry) == ("task" in entry)
    ]
    assert both_or_none == []


def test_no_golden_file_is_larger_than_one_megabyte() -> None:
    too_large = [
        path.relative_to(GOLDEN).as_posix()
        for path in GOLDEN.rglob("*")
        if path.is_file() and path.stat().st_size > MAX_BYTES
    ]
    assert too_large == []
