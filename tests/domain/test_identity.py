# SPDX-License-Identifier: Apache-2.0
"""PackageName, DeviceId and SessionId."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import DeviceId, PackageName, SessionId

SEGMENTS = st.from_regex(r"[A-Za-z][A-Za-z0-9_]{0,8}", fullmatch=True)
PACKAGE_NAMES = st.lists(SEGMENTS, min_size=2, max_size=6).map(".".join)


@pytest.mark.parametrize("value", ["a.b", "com.example.app", "Com.Example_1.App2"])
def test_package_name_accepts_valid_names(value: str) -> None:
    assert PackageName(value).value == value


@pytest.mark.parametrize(
    "value",
    [
        "",
        "app",
        ".com.app",
        "com.app.",
        "com..app",
        "com.1app",
        "com._app",
        "1com.app",
        "com.ex ample",
        "com.ex-ample",
        "com.exämple",
        "com.app\n",
    ],
)
def test_package_name_rejects_invalid_names(value: str) -> None:
    with pytest.raises(InvariantViolation):
        PackageName(value)


def test_package_name_has_at_most_255_characters() -> None:
    longest = "a." + "b" * 253

    assert len(PackageName(longest).value) == 255
    with pytest.raises(InvariantViolation):
        PackageName(longest + "b")


@given(PACKAGE_NAMES)
def test_package_name_accepts_generated_names(value: str) -> None:
    assert PackageName(value).value == value


@given(PACKAGE_NAMES, st.sampled_from(" -/:$é\n\0"), st.data())
def test_package_name_rejects_a_forbidden_character_anywhere(
    value: str, character: str, data: st.DataObject
) -> None:
    position = data.draw(st.integers(0, len(value)))

    with pytest.raises(InvariantViolation):
        PackageName(value[:position] + character + value[position:])


@given(SEGMENTS)
def test_package_name_rejects_a_single_segment(segment: str) -> None:
    with pytest.raises(InvariantViolation):
        PackageName(segment)


@given(PACKAGE_NAMES, st.sampled_from("0123456789_."))
def test_package_name_rejects_a_segment_not_starting_with_a_letter(
    value: str, character: str
) -> None:
    with pytest.raises(InvariantViolation):
        PackageName(f"{value}.{character}a")


@pytest.mark.parametrize("value", ["emulator-5554", "192.168.1.20:5555", "x"])
def test_device_id_is_opaque(value: str) -> None:
    assert DeviceId(value).value == value


@pytest.mark.parametrize("value", ["", " ", "a b", "a\t", "\nabc", "a\u00a0b"])
def test_device_id_rejects_empty_and_whitespace(value: str) -> None:
    with pytest.raises(InvariantViolation):
        DeviceId(value)


def test_session_id_is_not_empty() -> None:
    assert SessionId("s").value == "s"
    with pytest.raises(InvariantViolation):
        SessionId("")
