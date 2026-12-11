# SPDX-License-Identifier: Apache-2.0
"""What `doctor` finds and says."""

import pytest

from bombarda.domain.diagnostics import (
    NO_USB_ACCESS,
    AdbDeviceState,
    CheckResult,
    CheckStatus,
    JavaReport,
    ToolReport,
    add_blocked_devices,
)
from bombarda.domain.errors import InvariantViolation


def test_a_check_that_passes_needs_no_advice() -> None:
    assert CheckResult("adb", CheckStatus.OK, "found").advice == ""


@pytest.mark.parametrize("status", [CheckStatus.WARNING, CheckStatus.ERROR])
def test_a_warning_or_an_error_says_how_to_fix_it(status: CheckStatus) -> None:
    assert CheckResult("adb", status, "missing", "install it").advice == "install it"
    with pytest.raises(InvariantViolation, match="adb"):
        CheckResult("adb", status, "missing")


@pytest.mark.parametrize(("name", "detail"), [("", "found"), ("adb", "")])
def test_a_check_has_a_name_and_a_detail(name: str, detail: str) -> None:
    with pytest.raises(InvariantViolation):
        CheckResult(name, CheckStatus.OK, detail)


def test_a_version_comes_from_a_program_that_was_found_and_answers() -> None:
    assert ToolReport("/sdk/adb", "1.0.41").version == "1.0.41"
    with pytest.raises(InvariantViolation):
        ToolReport(None, "1.0.41")
    with pytest.raises(InvariantViolation):
        JavaReport("/jdk/bin/java", "21", problem="did not answer", major=21)


@pytest.mark.parametrize(
    ("state", "usable"),
    [("device", True), ("offline", False), ("unauthorized", False), ("no permissions", False)],
)
def test_only_a_device_in_state_device_is_usable(state: str, usable: bool) -> None:
    assert AdbDeviceState("SERIAL1", state).usable is usable


@pytest.mark.parametrize(
    ("state", "name", "hint"),
    [
        ("unauthorized", "unauthorized", "accept the USB debugging prompt on the device"),
        ("offline", "offline", "reconnect it, or restart adb yourself"),
        (
            "no permissions (user in plugdev group; are your udev rules wrong?); see [x]",
            "no permissions",
            "add a udev rule for it, see `bombarda doctor`",
        ),
        ("no permissions", "no permissions", "add a udev rule for it, see `bombarda doctor`"),
        ("recovery", "recovery", "check `adb devices`"),
    ],
)
def test_a_device_that_is_not_ready_says_what_to_do(state: str, name: str, hint: str) -> None:
    device = AdbDeviceState("SERIAL1", state)

    assert (device.state_name, device.hint) == (name, hint)


def _blocked(serial: str) -> AdbDeviceState:
    return AdbDeviceState(serial, NO_USB_ACCESS)


_ANONYMOUS = AdbDeviceState("????????????", "no permissions (udev); see [x]")


@pytest.mark.parametrize(
    ("known", "blocked", "expected"),
    [
        ((), (_blocked("one"),), (_blocked("one"),)),
        (
            (AdbDeviceState("one", "device"),),
            (_blocked("one"),),
            (AdbDeviceState("one", "device"),),
        ),
        (
            (AdbDeviceState("one", "no permissions"),),
            (_blocked("one"),),
            (AdbDeviceState("one", "no permissions"),),
        ),
        ((_ANONYMOUS,), (_blocked("one"),), (_blocked("one"),)),
        ((_ANONYMOUS, _ANONYMOUS), (_blocked("one"),), (_ANONYMOUS, _blocked("one"))),
        ((_ANONYMOUS,), (), (_ANONYMOUS,)),
        (
            (AdbDeviceState("two", "offline"),),
            (_blocked("one"),),
            (AdbDeviceState("two", "offline"), _blocked("one")),
        ),
    ],
    ids=[
        "unknown to the server",
        "usable for the server",
        "named by the server",
        "anonymous for the server",
        "one for one",
        "nothing found",
        "another device",
    ],
)
def test_adds_the_blocked_devices_to_those_of_the_server(
    known: tuple[AdbDeviceState, ...],
    blocked: tuple[AdbDeviceState, ...],
    expected: tuple[AdbDeviceState, ...],
) -> None:
    assert add_blocked_devices(known, blocked) == expected


def test_a_device_that_cannot_be_opened_gets_the_hint_of_udev() -> None:
    device = _blocked("SERIAL1")

    assert not device.usable
    assert device.state_name == NO_USB_ACCESS
    assert device.hint == "add a udev rule for it, see `bombarda doctor`"
