# SPDX-License-Identifier: Apache-2.0
"""What an APK file on this host says about itself.

The binary manifest is read with `aapt2 dump xmltree`, whose output is the same from build-tools
34 to 36.1. Only the attributes of the `manifest` element are read.
"""

import re
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from bombarda.domain.errors import InstallFailed, InvariantViolation, PortError
from bombarda.domain.identity import PackageName
from bombarda.infrastructure.platforms.android.sdk import find_aapt2

_MANIFEST = "AndroidManifest.xml"
_ELEMENT = re.compile(r"^( *)E: manifest \(line=\d+\)\n", re.MULTILINE)
# `A: [namespace:]name[(resource id)]=`
_NAME = r"A: (?:[^=(\n]*:)?(?P<name>[A-Za-z]+)(?:\((?P<id>0x[0-9a-f]+)\))?="
# A string is printed twice, as it is, and may hold line breaks: both copies are consumed.
_VALUE = (
    r'(?:"(?P<string>(?s:.*?))" \(Raw: "(?P=string)"\)|"(?P<plain>[^"\n]*)"|(?P<other>[^"\n]*))\n'
)

# Resource ids of the `android:` attributes that are read.
_VERSION_CODE = "0x0101021b"
_VERSION_CODE_MAJOR = "0x01010576"
_REQUIRED_SPLIT_TYPES = "0x0101064e"
_SPLIT_TYPES = "0x0101064f"
# A version code and its major part are 32-bit.
_LARGEST_HALF = 2**32 - 1
_SPLIT_NAME = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]*")


@dataclass(frozen=True)
class ApkManifest:
    """One APK of an app: the base, which has no `split`, or one of its splits."""

    path: Path
    package: PackageName
    version_code: int  # the long version code, as the device reports it
    split: str | None
    split_types: frozenset[str]
    required_split_types: frozenset[str]


class ManifestDumper(Protocol):
    """The blocking call this needs. `Aapt2Transport` makes it."""

    def dump_manifest(self, aapt2: str, apk: Path) -> str: ...


class ApkReader:
    """Read APK files. Making it looks for no binary and starts no process."""

    def __init__(
        self, dumper: ManifestDumper, locate: Callable[[], str | None] = find_aapt2
    ) -> None:
        self._dumper = dumper
        self._locate = locate

    def read(self, apk: Path) -> ApkManifest:
        """Read one file, or raise `InstallFailed`. It blocks."""
        check_archive(apk)
        aapt2 = self._locate()
        if aapt2 is None:
            raise InstallFailed(
                "aapt2 was not found: install the Android SDK build-tools and set ANDROID_HOME, "
                "or run `bombarda doctor`"
            )
        try:
            output = self._dumper.dump_manifest(aapt2, apk)
        except PortError as error:
            raise InstallFailed(str(error)) from error
        return parse_manifest(output, apk)


def check_archive(apk: Path) -> None:
    """Refuse what is not an APK by looking at the file alone."""
    try:
        with zipfile.ZipFile(apk) as archive:
            names = set(archive.namelist())
    except FileNotFoundError as error:
        raise InstallFailed(f"{apk.name}: no such file") from error
    except (OSError, zipfile.BadZipFile) as error:
        raise InstallFailed(f"{apk.name} is not an APK: {error}") from error
    if _MANIFEST not in names:
        if "toc.pb" in names:
            raise InstallFailed(f"{apk.name} is a set of APKs (.apks): give it without other files")
        raise InstallFailed(
            f"{apk.name} is not an APK: it has no {_MANIFEST} (.xapk and .apkm are not supported)"
        )
    # `adb install-multiple` silently leaves out a file with another suffix.
    if apk.suffix.lower() != ".apk":
        raise InstallFailed(f"{apk.name}: the name of an APK ends with .apk")


def parse_manifest(output: str, path: Path) -> ApkManifest:
    """Read the output of `aapt2 dump xmltree --file AndroidManifest.xml`."""
    attributes = _manifest_attributes(output.replace("\r\n", "\n") + "\n", path)
    package = attributes.get("package")
    if package is None:
        raise _unreadable(path, "it names no package")
    try:
        name = PackageName(package)
    except InvariantViolation as error:
        raise _unreadable(path, str(error)) from error
    split = attributes.get("split")
    if split is not None and not _SPLIT_NAME.fullmatch(split):
        raise _unreadable(path, f"invalid split name: {split!r}")
    if _VERSION_CODE not in attributes:
        raise _unreadable(path, "it has no versionCode")
    major = _number(attributes.get(_VERSION_CODE_MAJOR, "0"), path)
    return ApkManifest(
        path=path,
        package=name,
        version_code=(major << 32) | _number(attributes[_VERSION_CODE], path),
        split=split,
        split_types=_types(attributes.get(_SPLIT_TYPES, "")),
        required_split_types=_types(attributes.get(_REQUIRED_SPLIT_TYPES, "")),
    )


def _manifest_attributes(output: str, path: Path) -> dict[str, str]:
    """The attributes of the `manifest` element, by resource id if they have one, else by name."""
    element = _ELEMENT.search(output)
    if element is None:
        raise _unreadable(path, "aapt2 printed no manifest element")
    line = re.compile(" " * (len(element[1]) + 2) + _NAME + _VALUE)
    attributes: dict[str, str] = {}
    position = element.end()
    while match := line.match(output, position):
        key = match["id"] or match["name"]
        value = next(v for v in match.group("string", "plain", "other") if v is not None)
        if key in attributes:
            raise _unreadable(path, f"the attribute {match['name']} is there twice")
        attributes[key] = value
        position = match.end()
    return attributes


def _number(value: str, path: Path) -> int:
    try:
        number = int(value, 0)
    except ValueError:
        number = -1
    if not 0 <= number <= _LARGEST_HALF:
        raise _unreadable(path, f"invalid version code: {value!r}")
    return number


def _types(value: str) -> frozenset[str]:
    return frozenset(name.strip() for name in value.split(",") if name.strip())


def _unreadable(path: Path, reason: str) -> InstallFailed:
    return InstallFailed(f"the manifest of {path.name} cannot be read: {reason}")
