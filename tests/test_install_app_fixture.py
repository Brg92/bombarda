# SPDX-License-Identifier: Apache-2.0
"""The committed builds of the install test app are the ones its checksums name."""

import hashlib
import zipfile
from pathlib import Path

TESTS = Path(__file__).resolve().parent
FIXTURE = TESTS.parent / "fixtures" / "install-app"
SELECTIONS = TESTS / "infrastructure" / "platforms" / "android" / "apks_fixtures"
MAX_APK_BYTES = 200_000  # the single APKs together
MAX_APKS_BYTES = 1_000_000  # the archive with every split (ADR-0059)


def test_the_committed_files_match_their_checksums() -> None:
    sums = (FIXTURE / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    listed = {name: digest for digest, name in (line.split() for line in sums)}
    built = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (FIXTURE / "dist").iterdir()
    }

    assert built == listed


def test_the_committed_files_stay_small() -> None:
    assert sum(path.stat().st_size for path in (FIXTURE / "dist").glob("*.apk")) <= MAX_APK_BYTES
    assert (FIXTURE / "dist" / "app.apks").stat().st_size <= MAX_APKS_BYTES


def test_the_selections_recorded_for_the_app_are_those_of_its_archive() -> None:
    with zipfile.ZipFile(FIXTURE / "dist" / "app.apks") as archive:
        assert archive.read("toc.pb") == (SELECTIONS / "default.toc.pb").read_bytes()
