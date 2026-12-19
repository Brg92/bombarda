# SPDX-License-Identifier: Apache-2.0
"""The string table of a DEX file, read without decoding any code (ADR-0047).

The header gives the number and the offset of the string ids; each id is the offset of a string:
its length in UTF-16 units as a ULEB128, then its MUTF-8 bytes up to a zero byte. The strings are
returned as bytes: the type descriptors such as `Landroid/webkit/WebView;` are ASCII.
"""

import struct

# The versions of the format, from Android 1.0 (035) to the container format (041).
_VERSIONS = frozenset({b"035", b"036", b"037", b"038", b"039", b"040", b"041"})
_HEADER_SIZE = 0x70
_ENDIAN_CONSTANT = 0x12345678
_ENDIAN_TAG_OFFSET = 0x28
_STRING_IDS_OFFSET = 0x38
_LONGEST_ULEB128 = 5

# Beyond these limits the signals of a DEX file are skipped, not the analysis.
MAX_DEX_BYTES = 64 * 2**20
MAX_STRINGS = 2**20


class MalformedDex(ValueError):
    """The file is not a DEX file that can be read."""


class DexTooLarge(ValueError):
    """The file is larger than what is read."""


def dex_strings(data: bytes, max_strings: int = MAX_STRINGS) -> tuple[bytes, ...]:
    """Every string of the table, in order, or `MalformedDex` or `DexTooLarge`."""
    if len(data) > MAX_DEX_BYTES:
        raise DexTooLarge(f"{len(data)} bytes, more than {MAX_DEX_BYTES}")
    if len(data) < _HEADER_SIZE:
        raise MalformedDex(f"{len(data)} bytes are shorter than the header")
    if data[:4] != b"dex\n" or data[4:7] not in _VERSIONS or data[7] != 0:
        raise MalformedDex(f"unknown magic {data[:8]!r}")
    (endian,) = struct.unpack_from("<I", data, _ENDIAN_TAG_OFFSET)
    if endian != _ENDIAN_CONSTANT:
        raise MalformedDex(f"unsupported endian tag 0x{endian:08x}")
    count, table = struct.unpack_from("<II", data, _STRING_IDS_OFFSET)
    if count > max_strings:
        raise DexTooLarge(f"{count} strings, more than {max_strings}")
    if count and not _HEADER_SIZE <= table <= len(data) - 4 * count:
        raise MalformedDex(f"the string ids at {table} are outside the file")
    offsets = struct.unpack_from(f"<{count}I", data, table) if count else ()
    return tuple(_string(data, offset) for offset in offsets)


def _string(data: bytes, offset: int) -> bytes:
    position = offset
    for _ in range(_LONGEST_ULEB128):
        if position >= len(data):
            raise MalformedDex(f"the string at {offset} is outside the file")
        position += 1
        if data[position - 1] < 0x80:
            break
    else:
        raise MalformedDex(f"the length of the string at {offset} is too long")
    end = data.find(b"\0", position)
    if end < 0:
        raise MalformedDex(f"the string at {offset} has no end")
    return data[position:end]
