# SPDX-License-Identifier: Apache-2.0
"""The protobuf wire format, as much of it as `toc.pb` needs (ADR-0039)."""

from dataclasses import dataclass

VARINT = 0
FIXED64 = 1
BYTES = 2
FIXED32 = 5
_FIXED_SIZES = {FIXED64: 8, FIXED32: 4}
# A varint holds at most 64 bits, in ten bytes.
_VARINT_SHIFTS = range(0, 70, 7)
_VARINT_LIMIT = 2**64


class MalformedMessage(ValueError):
    """The bytes are not a protobuf message."""


@dataclass(frozen=True)
class Field:
    number: int
    wire_type: int
    value: int | bytes  # an `int` for a varint, the raw bytes otherwise


def read_message(data: bytes) -> list[Field]:
    """The fields of one message, in the order they are written."""
    fields: list[Field] = []
    position = 0
    while position < len(data):
        key, position = _varint(data, position)
        number, wire_type = key >> 3, key & 7
        if number == 0:
            raise MalformedMessage("a field has the number 0")
        value: int | bytes
        if wire_type == VARINT:
            value, position = _varint(data, position)
        else:
            if wire_type == BYTES:
                size, position = _varint(data, position)
            elif wire_type in _FIXED_SIZES:
                size = _FIXED_SIZES[wire_type]
            else:
                raise MalformedMessage(f"unknown wire type {wire_type}")
            if size > len(data) - position:
                raise MalformedMessage("a field ends after its message")
            value = data[position : position + size]
            position += size
        fields.append(Field(number, wire_type, value))
    return fields


def _varint(data: bytes, position: int) -> tuple[int, int]:
    value = 0
    for shift in _VARINT_SHIFTS:
        if position >= len(data):
            raise MalformedMessage("a number is cut short")
        byte = data[position]
        position += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            if value >= _VARINT_LIMIT:
                break
            return value, position
    raise MalformedMessage("a number is longer than 64 bits")
