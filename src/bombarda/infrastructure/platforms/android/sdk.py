# SPDX-License-Identifier: Apache-2.0
"""Where the binaries of the Android SDK are on this host."""

import os
from collections.abc import Mapping
from pathlib import PurePath
from typing import Protocol

from bombarda.infrastructure.platforms.android.transport.tools import ToolTransport
from bombarda.infrastructure.platforms.android.versions import newest_first

_SDK_VARIABLES = ("ANDROID_HOME", "ANDROID_SDK_ROOT")


class SdkFiles(Protocol):
    """The blocking calls this needs. `ToolTransport` makes them."""

    def which(self, name: str) -> str | None: ...

    def is_executable(self, path: str) -> bool: ...

    def list_directory(self, path: str) -> list[str]: ...


def find_aapt2(
    environment: Mapping[str, str] | None = None, files: SdkFiles | None = None
) -> str | None:
    """The `aapt2` that an install runs and `doctor` checks (ADR-0042).

    The one of the newest build-tools that has it under `ANDROID_HOME`, then under
    `ANDROID_SDK_ROOT`, else the one on `PATH`. It has to be a file that can be executed.
    """
    variables = os.environ if environment is None else environment
    host = ToolTransport() if files is None else files
    for name in _SDK_VARIABLES:
        if not (root := variables.get(name)):
            continue
        build_tools = str(PurePath(root, "build-tools"))
        for version in newest_first(host.list_directory(build_tools)):
            path = str(PurePath(build_tools, version, "aapt2"))
            if host.is_executable(path):
                return path
    return host.which("aapt2")
