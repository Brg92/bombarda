# SPDX-License-Identifier: Apache-2.0
"""An application as the device that holds it reports it (ADR-0037)."""

from dataclasses import dataclass

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName


@dataclass(frozen=True)
class InstalledApp:
    """One installed application and what the device says of its version.

    A version the device does not report is `None`. It is not `AppMetadata`, which is read
    from the package files.
    """

    package: PackageName
    version_name: str | None
    version_code: int | None

    def __post_init__(self) -> None:
        if self.version_code is not None and self.version_code < 0:
            raise InvariantViolation(f"a version code cannot be negative, got {self.version_code}")
