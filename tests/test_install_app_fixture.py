# SPDX-License-Identifier: Apache-2.0
"""The committed builds of the install test app are the ones its checksums name."""

import hashlib
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "install-app"
MAX_TOTAL_BYTES = 200_000


def test_the_committed_files_match_their_checksums() -> None:
    sums = (FIXTURE / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    listed = {name: digest for digest, name in (line.split() for line in sums)}
    built = {
        path.name: hashlib.sha256(path.read_bytes()).hexdigest()
        for path in (FIXTURE / "dist").iterdir()
    }

    assert built == listed


def test_the_committed_files_stay_small() -> None:
    assert sum(path.stat().st_size for path in (FIXTURE / "dist").iterdir()) <= MAX_TOTAL_BYTES
