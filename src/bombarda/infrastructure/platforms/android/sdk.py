# SPDX-License-Identifier: Apache-2.0
"""Where the binaries of the Android SDK are on this host."""

import os
import re
import shutil
from collections.abc import Callable, Mapping
from pathlib import Path

# `36.1.0`, or `36.0.0-rc1`.
_VERSION = re.compile(r"(\d+(?:\.\d+)*)(?:-rc(\d+))?")
_SDK_VARIABLES = ("ANDROID_HOME", "ANDROID_SDK_ROOT")


def find_aapt2(
    environment: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> str | None:
    """The `aapt2` of the newest build-tools of the SDK, else the one on `PATH`.

    The SDK is the one `ANDROID_HOME` names, then the one `ANDROID_SDK_ROOT` names.
    """
    variables = os.environ if environment is None else environment
    for name in _SDK_VARIABLES:
        root = variables.get(name)
        if root and (found := _newest_aapt2(Path(root) / "build-tools")):
            return found
    return which("aapt2")


def _newest_aapt2(build_tools: Path) -> str | None:
    try:
        folders = list(build_tools.iterdir())
    except OSError:
        return None
    versions: list[tuple[tuple[int, ...], float, Path]] = []
    for folder in folders:
        match = _VERSION.fullmatch(folder.name)
        binary = folder / "aapt2"
        if match and binary.is_file() and os.access(binary, os.X_OK):
            numbers = tuple(int(part) for part in match[1].split("."))
            candidate = float("inf") if match[2] is None else float(match[2])
            versions.append((numbers, candidate, binary))
    if not versions:
        return None
    return str(max(versions)[2])
