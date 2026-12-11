# SPDX-License-Identifier: Apache-2.0
"""What the package manager of a device says about the installed apps (ADR-0037, ADR-0038)."""

import logging
import re
from collections.abc import Sequence

from bombarda.domain.errors import CaptureFailed, InvariantViolation, PortError
from bombarda.domain.identity import PackageName

_logger = logging.getLogger(__name__)

_LISTED = "package:"
_ENTRY = re.compile(r"  Package \[(?P<name>[^\]]*)\]")
_VERSION_CODE = "    versionCode="
_VERSION_NAME = "    versionName="
# Updated system apps come again below this line, with the versions of the factory image.
_FACTORY_VERSIONS = "Hidden system packages:"
# A version code is a Java `long`.
_LONGEST_VERSION_CODE = 19
_BASE_APK = "base.apk"
# A name to give to a file on this host: no separator, no control character, not hidden.
_APK_NAME = re.compile(r"[^./\-\x00-\x1f][^/\x00-\x1f]*\.apk")


def parse_package_list(output: str) -> list[PackageName]:
    """Read the `package:<name>` lines of `pm list packages`, without repetitions.

    The shell gives no exit status, so any other line is taken as the error of the command and
    raises `PortError`.
    """
    packages: dict[PackageName, None] = {}
    for line in _lines(output):
        text = line.strip()
        if not text:
            continue
        if not text.startswith(_LISTED):
            raise PortError(f"the packages could not be listed: {text}")
        try:
            packages[PackageName(text.removeprefix(_LISTED))] = None
        except InvariantViolation as error:
            raise PortError(f"the packages could not be listed: {text}: {error}") from error
    return list(packages)


def parse_package_versions(output: str) -> dict[PackageName, tuple[str | None, int | None]]:
    """Read the version name and code of each package from the cut `dumpsys package packages`.

    Only the first entry of a package counts, and a version that cannot be read is `None`.
    """
    entries: dict[PackageName, dict[str, str]] = {}
    entry: dict[str, str] | None = None
    for line in _lines(output):
        if line.startswith(_FACTORY_VERSIONS):
            break
        if header := _ENTRY.match(line):
            entry = _new_entry(entries, header["name"])
        elif entry is not None:
            for field in (_VERSION_CODE, _VERSION_NAME):
                if line.startswith(field):
                    entry.setdefault(field, line.removeprefix(field))
    return {
        package: (
            _version_name(fields.get(_VERSION_NAME)),
            _version_code(package, fields.get(_VERSION_CODE)),
        )
        for package, fields in entries.items()
    }


def parse_package_paths(output: str) -> list[str]:
    """Read the `package:<path>` lines of `pm path`. No line means the app is not installed.

    Any other line is taken as the error of the command and raises `PortError`.
    """
    paths: list[str] = []
    for line in _lines(output):
        if not line.strip():
            continue
        path = line.removeprefix(_LISTED)
        if not line.startswith(_LISTED) or not path.startswith("/"):
            raise PortError(f"the files of the app could not be listed: {line.strip()}")
        paths.append(path)
    return paths


def files_to_pull(paths: Sequence[str]) -> list[tuple[str, str]]:
    """Pair each file of an installed app with the name it keeps on this host, the base first.

    The base is `base.apk`; an app of a single file may call it otherwise. Two files of the same
    name would overwrite each other, so they raise `CaptureFailed`, as unusable names do.
    """
    files: dict[str, str] = {}
    for path in paths:
        name = path.rpartition("/")[2]
        if not _APK_NAME.fullmatch(name):
            raise CaptureFailed(f"unexpected file of the app: {path!r}")
        if name in files:
            raise CaptureFailed(f"two files of the app are named {name}: {files[name]}, {path}")
        files[name] = path
    if len(files) > 1 and _BASE_APK not in files:
        raise CaptureFailed(f"the app has no {_BASE_APK} among its files: {', '.join(files)}")
    return [(files[name], name) for name in sorted(files, key=lambda name: name != _BASE_APK)]


def parse_file_size(output: str, path: str) -> int:
    """Read the output of `stat -c %s`."""
    size = output.strip()
    if not (size.isascii() and size.isdigit()):
        raise CaptureFailed(f"the size of {path} could not be read: {size}")
    return int(size)


def _lines(output: str) -> list[str]:
    # Only a line feed ends a line: a version name may hold other separators.
    return output.replace("\r\n", "\n").split("\n")


def _new_entry(entries: dict[PackageName, dict[str, str]], name: str) -> dict[str, str] | None:
    """Open the entry of a package; `None` when its lines have to be ignored."""
    try:
        package = PackageName(name)
    except InvariantViolation:  # the dump also holds the system package `android`
        return None
    if package in entries:
        return None
    entries[package] = {}
    return entries[package]


def _version_name(value: str | None) -> str | None:
    name = (value or "").strip()
    return None if name in ("", "null") else name


def _version_code(package: PackageName, value: str | None) -> int | None:
    """Read `<code> minSdk=<n> targetSdk=<n>`."""
    if value is None:
        return None
    code = value.partition(" ")[0].strip()
    if code.isascii() and code.isdigit() and len(code) <= _LONGEST_VERSION_CODE:
        return int(code)
    _logger.warning("unreadable version code of %s: %r", package.value, code)
    return None
