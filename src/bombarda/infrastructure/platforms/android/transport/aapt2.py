# SPDX-License-Identifier: Apache-2.0
"""A thin wrapper around the `aapt2` binary: no parsing and no decisions (ADR-0019)."""

import subprocess
from pathlib import Path

from bombarda.domain.errors import PortError

_TIMEOUT_SECONDS = 60.0


class Aapt2Transport:
    """The calls Bombarda makes to `aapt2`. They block."""

    def dump_manifest(self, aapt2: str, apk: Path) -> str:
        """The binary manifest of an APK, as `aapt2 dump xmltree` prints it."""
        return _run(
            [aapt2, "dump", "xmltree", str(apk.absolute()), "--file", "AndroidManifest.xml"], apk
        )

    def dump_resources(self, aapt2: str, apk: Path) -> str:
        """The resource table of an APK, as `aapt2 dump resources` prints it."""
        return _run([aapt2, "dump", "resources", str(apk.absolute())], apk)


def _run(command: list[str], apk: Path) -> str:
    try:
        result = subprocess.run(command, capture_output=True, timeout=_TIMEOUT_SECONDS, check=False)
    except (OSError, subprocess.SubprocessError) as error:
        raise PortError(f"aapt2 could not be run: {error}") from error
    if result.returncode != 0:
        reason = result.stderr.decode("utf-8", errors="replace").strip()
        raise PortError(f"aapt2 could not read {apk.name}: {reason}")
    return result.stdout.decode("utf-8", errors="replace")
