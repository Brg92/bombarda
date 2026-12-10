# SPDX-License-Identifier: Apache-2.0
"""A guard for ADR-0031: the `adb` binary embedded in `adbutils` must never be looked up."""

from typing import NoReturn

import pytest

# Every name under which `adbutils` 2.x calls its binary resolution, and where the wheel's own
# binary is looked up.
_LOOKUPS = (
    "adbutils.adb_path",
    "adbutils._adb.adb_path",
    "adbutils._device_base.adb_path",
    "adbutils._utils.adb_path",
    "adbutils._utils._get_bin_dir",
    "adbutils.screenrecord.adb_path",
)


def _reached() -> NoReturn:
    raise AssertionError("adbutils looked for an adb binary of its own")


def forbid_embedded_adb(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _LOOKUPS:
        monkeypatch.setattr(name, _reached)
