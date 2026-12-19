# SPDX-License-Identifier: Apache-2.0
"""Value objects that name an application, a device and a session."""

import re
from dataclasses import dataclass

from bombarda.domain.errors import InvariantViolation

_PACKAGE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+")
_PACKAGE_NAME_MAX_LENGTH = 255


@dataclass(frozen=True)
class PackageName:
    """Name of an application package, such as `com.example.app`."""

    value: str

    def __post_init__(self) -> None:
        if len(self.value) > _PACKAGE_NAME_MAX_LENGTH:
            raise InvariantViolation(
                f"a package name has at most {_PACKAGE_NAME_MAX_LENGTH} characters, "
                f"got {len(self.value)}"
            )
        if _PACKAGE_NAME.fullmatch(self.value) is None:
            raise InvariantViolation(f"invalid package name: {self.value!r}")


@dataclass(frozen=True)
class DeviceId:
    """Identifier of a device. Opaque to the domain, but printable.

    A serial comes from the device or from the host, and ends up in the terminal and in paths: no
    whitespace and no character that `str.isprintable` rejects (escape sequences, NUL, line
    separators, bidirectional overrides).
    """

    value: str

    def __post_init__(self) -> None:
        if (
            not self.value
            or not self.value.isprintable()
            or any(character.isspace() for character in self.value)
        ):
            # `repr` escapes what it cannot print, so the message is safe to show.
            raise InvariantViolation(
                f"a device id is non-empty, printable and has no whitespace, got {self.value!r}"
            )


@dataclass(frozen=True)
class SessionId:
    """Identifier of a test session."""

    value: str

    def __post_init__(self) -> None:
        if not self.value:
            raise InvariantViolation("a session id cannot be empty")
