# SPDX-License-Identifier: Apache-2.0
import contextlib

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.infrastructure.platforms.android.wire import (
    BYTES,
    FIXED32,
    FIXED64,
    VARINT,
    Field,
    MalformedMessage,
    read_message,
)
from tests.fakes.toc import field, message, varint

_NUMBERS = st.integers(min_value=1, max_value=2**29 - 1)
_VALUES = st.one_of(st.integers(min_value=0, max_value=2**64 - 1), st.binary(max_size=200))


@given(st.lists(st.tuples(_NUMBERS, _VALUES), max_size=8))
def test_reads_back_what_was_written(written: list[tuple[int, int | bytes]]) -> None:
    data = message(*(field(number, value) for number, value in written))

    assert read_message(data) == [
        Field(number, VARINT if isinstance(value, int) else BYTES, value)
        for number, value in written
    ]


@given(_NUMBERS, st.binary(min_size=1, max_size=50), st.data())
def test_refuses_a_message_cut_inside_a_field(
    number: int, value: bytes, data: st.DataObject
) -> None:
    whole = field(number, value)
    end = data.draw(st.integers(min_value=1, max_value=len(whole) - 1))

    with pytest.raises(MalformedMessage):
        read_message(whole[:end])


@given(st.binary(max_size=64))
def test_any_bytes_are_read_or_refused(data: bytes) -> None:
    with contextlib.suppress(MalformedMessage):
        read_message(data)


def test_keeps_the_bytes_of_fixed_size_fields() -> None:
    data = varint(1 << 3 | FIXED32) + b"abcd" + varint(2 << 3 | FIXED64) + b"abcdefgh"

    assert read_message(data) == [Field(1, FIXED32, b"abcd"), Field(2, FIXED64, b"abcdefgh")]


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (field(0, 1), "number 0"),
        (varint(1 << 3 | 3), "wire type 3"),
        (varint(1 << 3 | FIXED32) + b"ab", "ends after"),
        (b"\x08" + b"\xff" * 10 + b"\x01", "longer than 64 bits"),
        (b"\x08" + b"\xff" * 9 + b"\x7f", "longer than 64 bits"),
    ],
)
def test_refuses_what_is_not_a_message(data: bytes, reason: str) -> None:
    with pytest.raises(MalformedMessage, match=reason):
        read_message(data)
