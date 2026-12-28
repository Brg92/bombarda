# SPDX-License-Identifier: Apache-2.0
"""The dummy app on the device of an opt-in test, through the system `adb` alone."""

import subprocess
from pathlib import Path

from tests.e2e.oracle import PACKAGE

APK = Path(__file__).resolve().parents[2] / "fixtures" / "dummy-app" / "dist" / "dummy.apk"


def adb(serial: str, *arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["adb", "-s", serial, *arguments], capture_output=True, text=True, check=False, timeout=180
    )


def install_dummy(serial: str) -> None:
    """Install the committed app, or reinstall it, with no data of an earlier run."""
    installed = adb(serial, "install", "-r", str(APK))
    assert installed.returncode == 0, installed.stderr
    clear_dummy(serial)


def clear_dummy(serial: str) -> None:
    cleared = adb(serial, "shell", "pm", "clear", PACKAGE)
    assert cleared.returncode == 0, cleared.stderr


def remove_dummy(serial: str) -> None:
    """Stop and uninstall the app, which also cancels a service restart it has pending."""
    adb(serial, "shell", "am", "force-stop", PACKAGE)
    adb(serial, "uninstall", PACKAGE)
