# SPDX-License-Identifier: Apache-2.0
"""APK files for the tests: archives whose manifest is already the text `aapt2` would print."""

import zipfile
from pathlib import Path

from bombarda.domain.errors import PortError

_ANDROID = "http://schemas.android.com/apk/res/android:"


def manifest_dump(
    package: str = "dev.bombarda.testapp",
    version_code: str | None = "1",
    split: str | None = None,
    split_types: str = "",
    required_split_types: str = "",
) -> str:
    """The `manifest` element as `aapt2 dump xmltree` prints it."""
    lines = ["N: android=http://schemas.android.com/apk/res/android (line=1)"]
    lines.append("  E: manifest (line=1)")
    if version_code is not None:
        lines.append(f"    A: {_ANDROID}versionCode(0x0101021b)={version_code}")
    if required_split_types:
        value = f'"{required_split_types}" (Raw: "{required_split_types}")'
        lines.append(f"    A: {_ANDROID}requiredSplitTypes(0x0101064e)={value}")
    value = f'"{split_types}" (Raw: "{split_types}")' if split_types else '""'
    lines.append(f"    A: {_ANDROID}splitTypes(0x0101064f)={value}")
    lines.append(f'    A: package="{package}" (Raw: "{package}")')
    if split is not None:
        lines.append(f'    A: split="{split}" (Raw: "{split}")')
    return "".join(f"{line}\n" for line in lines)


def write_apk(path: Path, dump: str) -> Path:
    """Write a file that `check_archive` accepts and `FakeManifestDumper` reads back."""
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("AndroidManifest.xml", dump)
    return path


class FakeManifestDumper:
    def __init__(self, failure: PortError | None = None) -> None:
        self.ran_with: list[str] = []
        self._failure = failure

    def dump_manifest(self, aapt2: str, apk: Path) -> str:
        self.ran_with.append(aapt2)
        if self._failure is not None:
            raise self._failure
        with zipfile.ZipFile(apk) as archive:
            return archive.read("AndroidManifest.xml").decode()
