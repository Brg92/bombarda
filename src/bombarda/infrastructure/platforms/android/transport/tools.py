# SPDX-License-Identifier: Apache-2.0
"""Thin wrappers around the programs and folders of the host: no parsing and no decisions
(ADR-0019, ADR-0039). Every method blocks, and none changes the host.
"""

import os
import shutil
import subprocess
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from bombarda.domain.errors import PortError

# More than any version or error message takes.
_OUTPUT_BYTES = 65536


@dataclass(frozen=True)
class ToolRun:
    """How one run of a program ended; no `code` when it did not finish in time."""

    code: int | None
    stdout: str
    stderr: str


class ToolTransport:
    def which(self, name: str) -> str | None:
        return shutil.which(name)

    def is_file(self, path: str) -> bool:
        return Path(path).is_file()

    def is_executable(self, path: str) -> bool:
        return Path(path).is_file() and os.access(path, os.X_OK)

    def read_text(self, path: str) -> str:
        """What a file holds; nothing when it cannot be read."""
        try:
            return Path(path).read_text(errors="replace")
        except OSError:
            return ""

    def denies_access(self, path: str) -> bool:
        """Whether it is there and cannot be both read and written. It is not opened."""
        try:
            return Path(path).exists() and not os.access(path, os.R_OK | os.W_OK)
        except OSError:  # a folder of it cannot be searched
            return False

    def list_directory(self, path: str) -> list[str]:
        """The names in a folder; none when it cannot be read."""
        try:
            return [entry.name for entry in Path(path).iterdir()]
        except OSError:
            return []

    def run(self, command: Sequence[str], env: Mapping[str, str], timeout: float) -> ToolRun:
        """Run a program with this environment and no input.

        Its output goes to files and not to pipes: a process it starts and leaves behind would
        hold a pipe open and keep the call waiting after the time is up.
        """
        with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
            try:
                code = subprocess.run(
                    list(command),
                    check=False,
                    env=dict(env),
                    timeout=timeout,
                    stdin=subprocess.DEVNULL,
                    stdout=stdout,
                    stderr=stderr,
                ).returncode
            except subprocess.TimeoutExpired:
                code = None
            except (OSError, ValueError) as error:
                raise PortError(f"{command[0]} could not be run: {error}") from error
            return ToolRun(code, _text(stdout), _text(stderr))


def _text(output: IO[bytes]) -> str:
    output.seek(0)
    return output.read(_OUTPUT_BYTES).decode(errors="replace")
