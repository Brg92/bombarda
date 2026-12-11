# SPDX-License-Identifier: Apache-2.0
"""Where the AVDs of this user are, for the tests that start one.

Every test gets an empty `HOME` (`conftest.py`), and the emulator looks for its AVDs under it.
"""

from collections.abc import Mapping
from pathlib import Path

# With one of these set, the emulator does not need `HOME` to find them.
_ENOUGH = ("ANDROID_AVD_HOME", "ANDROID_EMULATOR_HOME", "ANDROID_SDK_HOME")


def avd_home(environ: Mapping[str, str]) -> str | None:
    """The `ANDROID_AVD_HOME` to set so that the AVDs of `environ` are still found.

    `None` when nothing has to be set. Read it before `HOME` is changed.
    """
    if any(environ.get(name) for name in _ENOUGH):
        return None
    # `avdmanager` keeps them under this one, but the emulator (37.3) does not read it.
    if user_home := environ.get("ANDROID_USER_HOME"):
        return str(Path(user_home, "avd"))
    if home := environ.get("HOME"):
        return str(Path(home, ".android", "avd"))
    return None
