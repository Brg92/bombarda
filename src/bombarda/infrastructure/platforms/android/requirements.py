# SPDX-License-Identifier: Apache-2.0
"""What an emulator needs from the host (ADR-0035 c and d), for the launcher and `doctor`."""

from collections.abc import Mapping
from pathlib import PurePath
from typing import Protocol

_SDK_VARIABLES = ("ANDROID_HOME", "ANDROID_SDK_ROOT")


class EmulatorFiles(Protocol):
    def which_emulator(self) -> str | None: ...

    def is_executable(self, path: str) -> bool: ...


class Virtualization(Protocol):
    def kvm_exists(self) -> bool: ...

    def kvm_accessible(self) -> bool: ...


def find_emulator(host: EmulatorFiles, environ: Mapping[str, str]) -> str | None:
    """The emulator of the SDK named by the environment, else the one on `PATH`."""
    for variable in _SDK_VARIABLES:
        if root := environ.get(variable):
            candidate = str(PurePath(root, "emulator", "emulator"))
            if host.is_executable(candidate):
                return candidate
    found = host.which_emulator()
    # `tools/emulator` is the launcher of old SDKs, which cannot start current system images.
    if found is not None and PurePath(found).parent.name != "tools":
        return found
    return None


def acceleration_problem(host: Virtualization) -> str:
    """Why `/dev/kvm` cannot be used, or an empty string."""
    if not host.kvm_exists():
        return (
            "/dev/kvm is missing: the emulator needs hardware virtualization. Enable it in "
            "the firmware and load the kvm kernel module"
        )
    if not host.kvm_accessible():
        return (
            "/dev/kvm is not readable and writable: add your user to the `kvm` group (or fix "
            "its udev rule) and log in again"
        )
    return ""
