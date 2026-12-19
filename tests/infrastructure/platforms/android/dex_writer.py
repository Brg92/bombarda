# SPDX-License-Identifier: Apache-2.0
"""A writer of the smallest DEX files the static mapper reads: a header and a string table."""

import struct

_HEADER_SIZE = 0x70


def _uleb128(value: int) -> bytes:
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        if value:
            out.append(byte | 0x80)
        else:
            out.append(byte)
            return bytes(out)


def write_dex(strings: list[bytes], version: bytes = b"035") -> bytes:
    """A DEX file whose string table holds `strings`, with nothing after the last one."""
    table = _HEADER_SIZE
    data_start = table + 4 * len(strings)
    data = bytearray()
    offsets: list[int] = []
    for string in strings:
        offsets.append(data_start + len(data))
        data += _uleb128(len(string)) + string + b"\0"
    header = bytearray(_HEADER_SIZE)
    header[:8] = b"dex\n" + version + b"\0"
    struct.pack_into("<I", header, 0x20, data_start + len(data))
    struct.pack_into("<I", header, 0x24, _HEADER_SIZE)
    struct.pack_into("<I", header, 0x28, 0x12345678)
    struct.pack_into("<II", header, 0x38, len(strings), table if strings else 0)
    return bytes(header) + struct.pack(f"<{len(strings)}I", *offsets) + bytes(data)
