# SPDX-License-Identifier: Apache-2.0
"""The installable files of an application."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppArtifact:
    """A base package and its splits (ADR-0009). The paths are values: nothing here opens them."""

    base: Path
    splits: tuple[Path, ...] = ()
