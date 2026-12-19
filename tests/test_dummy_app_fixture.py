# SPDX-License-Identifier: Apache-2.0
"""The committed build of the dummy app is the one its checksum names (ADR-0046)."""

import hashlib
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "dummy-app"
MAX_APK_BYTES = 300_000


def test_the_committed_apk_matches_its_checksum() -> None:
    sums = (FIXTURE / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    listed = {name: digest for digest, name in (line.split() for line in sums)}
    built = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (FIXTURE / "dist").iterdir()
    }

    assert built == listed


def test_the_committed_apk_stays_small() -> None:
    assert (FIXTURE / "dist" / "dummy.apk").stat().st_size <= MAX_APK_BYTES
