# SPDX-License-Identifier: Apache-2.0
"""What the package manager of a device says about the installed apps (ADR-0037)."""

import logging
import re

from bombarda.domain.errors import InvariantViolation, PortError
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
