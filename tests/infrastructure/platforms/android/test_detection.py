# SPDX-License-Identifier: Apache-2.0
"""The detection rules of ADR-0033. The outputs are written by hand: no device is recorded."""

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from bombarda.domain.device import DeviceKind, DeviceLink
from bombarda.domain.diagnostics import AdbDeviceState
from bombarda.domain.errors import InvariantViolation
from bombarda.infrastructure.platforms.android.detection import (
    device_info,
    device_kind,
    device_link,
    is_rooted,
    parse_device_states,
    parse_getprop,
)
from tests.fakes.adb_transport import getprop

_KEYS = st.from_regex(r"[a-z][a-z0-9_.\-]{0,30}", fullmatch=True)
_LINES = st.text(st.characters(blacklist_characters="\r\n", blacklist_categories=["Cs"]))


@given(st.dictionaries(_KEYS, _LINES))
def test_reads_back_every_property(properties: dict[str, str]) -> None:
    output = "".join(f"[{key}]: [{value}]\n" for key, value in properties.items())

    assert parse_getprop(output) == properties


@given(st.dictionaries(_KEYS, st.lists(_LINES, min_size=1, max_size=3).map("\n".join)))
def test_reads_values_of_several_lines(properties: dict[str, str]) -> None:
    # A value that holds the end of one property and the start of another cannot be told apart.
    assume(not any("]\n[" in value for value in properties.values()))
    output = "".join(f"[{key}]: [{value}]\n" for key, value in properties.items())

    assert parse_getprop(output) == properties


@given(st.text())
def test_never_fails_on_any_output(output: str) -> None:
    parse_getprop(output)


def test_reads_empty_bracketed_and_multiline_values() -> None:
    output = (
        "WARNING: linker: not a property\r\n"
        "[ro.empty]: []\r\n"
        "[ro.brackets]: [a]: [b] ]\r\n"
        "[persist.sys.boot.reason.history]: [reboot,1\r\nshutdown,2]\r\n"
        "[ro.last]: [x:y]"
    )

    assert parse_getprop(output) == {
        "ro.empty": "",
        "ro.brackets": "a]: [b] ",
        "persist.sys.boot.reason.history": "reboot,1\nshutdown,2",
        "ro.last": "x:y",
    }


@pytest.mark.parametrize(
    ("serial", "link"),
    [
        ("emulator-5554", DeviceLink.LOCAL),
        ("localhost:5555", DeviceLink.LOCAL),
        ("127.0.0.1:6555", DeviceLink.LOCAL),
        ("[::1]:5555", DeviceLink.LOCAL),
        ("192.0.2.17:5555", DeviceLink.NETWORK),
        ("[2001:db8::1]:5555", DeviceLink.NETWORK),
        ("phone.example.test:5555", DeviceLink.NETWORK),
        ("adb-SERIAL1-AbCd12._adb-tls-connect._tcp", DeviceLink.NETWORK),
        ("adb-SERIAL1-AbCd12._adb-tls-connect._tcp.", DeviceLink.NETWORK),
        ("adb-SERIAL1._adb._tcp", DeviceLink.NETWORK),
        ("SERIAL1", DeviceLink.USB),
        ("SERIAL:ABC", DeviceLink.USB),
        ("emulator-abc", DeviceLink.USB),
    ],
)
def test_tells_the_link_from_the_serial(serial: str, link: DeviceLink) -> None:
    assert device_link(serial) is link


@pytest.mark.parametrize(
    "properties",
    [
        {"ro.kernel.qemu": "1"},
        {"ro.boot.qemu": "1"},
        {"ro.hardware": "ranchu"},
        {"ro.hardware": "goldfish"},
    ],
)
def test_recognizes_a_virtual_device(properties: dict[str, str]) -> None:
    assert device_kind(properties) is DeviceKind.VIRTUAL


def test_any_other_device_is_physical() -> None:
    assert device_kind({"ro.kernel.qemu": "0", "ro.hardware": "qcom"}) is DeviceKind.PHYSICAL


@pytest.mark.parametrize(
    "probe",
    [
        "0",
        "0\n/system/bin/su",
        "2000\n/system/xbin/su",
        "2000\r\n/sbin/su\r\n",
        "uid=0(root) gid=0(root)",
        "WARNING: linker: something\n0",
    ],
)
def test_is_rooted_with_uid_0_or_su_on_the_path(probe: str) -> None:
    assert is_rooted(probe)


@pytest.mark.parametrize(
    "probe",
    [
        "",
        "2000",
        "10123",
        "uid=2000(shell) gid=2000(shell)",
        "2000\n/system/bin/sh: command: not found",
        "2000\n/system/bin/sudo",
    ],
)
def test_is_not_rooted_otherwise(probe: str) -> None:
    assert not is_rooted(probe)


def test_prefers_the_abi_list_and_drops_empty_and_repeated_abis() -> None:
    properties = parse_getprop(
        getprop(
            ro__build__version__sdk="29",
            ro__product__cpu__abilist="arm64-v8a, armeabi-v7a,,arm64-v8a,armeabi",
            ro__product__cpu__abi="x86",
        )
    )

    assert device_info("SERIAL1", properties, False).abis == (
        "arm64-v8a",
        "armeabi-v7a",
        "armeabi",
    )


def test_falls_back_to_the_device_name_when_there_is_no_model() -> None:
    properties = {"ro.build.version.sdk": "29", "ro.product.device": "generic"}

    assert device_info("SERIAL1", properties, False).model == "generic"


@pytest.mark.parametrize("sdk", ["", "unknown", "-1", "0", "29.1", " 29", "²"])
def test_rejects_an_unusable_api_level(sdk: str) -> None:
    with pytest.raises(InvariantViolation):
        device_info("SERIAL1", {"ro.build.version.sdk": sdk}, False)


# The states as adb words them; `no permissions` is what a host without the udev rules prints.
_NO_PERMISSIONS = (
    "no permissions (user in plugdev group; are your udev rules wrong?); "
    "see [http://developer.android.com/tools/device.html]"
)


def test_reads_the_state_of_every_device_as_adb_words_it() -> None:
    output = (
        "SERIAL1\tdevice\n"
        "SERIAL2\tunauthorized\n"
        "emulator-5554\toffline\n"
        f"????????????\t{_NO_PERMISSIONS}\n"
    )

    assert parse_device_states(output) == (
        AdbDeviceState("SERIAL1", "device"),
        AdbDeviceState("SERIAL2", "unauthorized"),
        AdbDeviceState("emulator-5554", "offline"),
        AdbDeviceState("????????????", _NO_PERMISSIONS),
    )


@pytest.mark.parametrize("output", ["", "\n", "no tab here\n", "\tdevice\n"])
def test_ignores_a_line_that_is_not_a_device(output: str) -> None:
    assert parse_device_states(output) == ()
