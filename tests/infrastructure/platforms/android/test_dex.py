# SPDX-License-Identifier: Apache-2.0
"""Reading the string table of a DEX file within limits (ADR-0047)."""

import contextlib
import struct
import zipfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.infrastructure.platforms.android.dex import (
    MAX_DEX_BYTES,
    DexTooLarge,
    MalformedDex,
    dex_strings,
)
from tests.infrastructure.platforms.android.dex_writer import write_dex

INSTALL_APP = Path(__file__).parents[4] / "fixtures" / "install-app" / "dist" / "app.apk"
# Strings without a zero byte, as MUTF-8 writes them.
_STRINGS = st.lists(
    st.binary(max_size=40).map(lambda b: b.replace(b"\0", b"\xc0\x80")), max_size=20
)


def test_reads_the_dex_of_the_install_test_app() -> None:
    with zipfile.ZipFile(INSTALL_APP) as archive:
        strings = dex_strings(archive.read("classes.dex"))

    assert b"Ldev/bombarda/testapp/MainActivity;" in strings
    assert b"Landroid/app/Activity;" in strings


@given(_STRINGS, st.sampled_from([b"035", b"039", b"041"]))
def test_reads_back_what_the_writer_wrote(strings: list[bytes], version: bytes) -> None:
    assert dex_strings(write_dex(strings, version)) == tuple(strings)


@given(_STRINGS, st.data())
def test_a_truncated_file_is_malformed(strings: list[bytes], data: st.DataObject) -> None:
    dex = write_dex(strings)
    cut = data.draw(st.integers(0, len(dex) - 1))

    with pytest.raises(MalformedDex):
        dex_strings(dex[:cut])


@given(st.binary(min_size=0x70, max_size=400), st.data())
def test_damaged_bytes_never_raise_anything_else(junk: bytes, data: st.DataObject) -> None:
    dex = bytearray(write_dex([b"La;", b"Lb;"]))
    position = data.draw(st.integers(0, len(dex) - 1))
    dex[position] = data.draw(st.integers(0, 255))
    for candidate in (bytes(dex), b"dex\n035\0" + junk[8:]):
        with contextlib.suppress(MalformedDex, DexTooLarge):
            dex_strings(candidate)


def _patched(offset: int, fmt: str, *values: int) -> bytes:
    dex = bytearray(write_dex([b"La;"]))
    struct.pack_into(fmt, dex, offset, *values)
    return bytes(dex)


@pytest.mark.parametrize(
    ("dex", "reason"),
    [
        (b"dex\n035\0", "shorter than the header"),
        (b"zip\n035\0" + bytes(0x68), "magic"),
        (b"dex\n034\0" + bytes(0x68), "magic"),
        (_patched(0x28, ">I", 0x12345678), "endian"),
        (_patched(0x3C, "<I", 0x10), "outside the file"),
        (_patched(0x38, "<I", 1000), "outside the file"),
        (_patched(0x70, "<I", 10_000), "outside the file"),
        (write_dex([b"La;"])[:-1] + b"x", "no end"),
        (_patched(0x74, "<5B", 0x80, 0x80, 0x80, 0x80, 0x80), "too long"),
    ],
)
def test_refuses_a_malformed_file(dex: bytes, reason: str) -> None:
    with pytest.raises(MalformedDex, match=reason):
        dex_strings(dex)


def test_refuses_more_strings_than_the_limit() -> None:
    with pytest.raises(DexTooLarge, match="strings"):
        dex_strings(write_dex([b"a", b"b", b"c"]), max_strings=2)


def test_refuses_a_file_larger_than_the_limit() -> None:
    with pytest.raises(DexTooLarge, match="bytes"):
        dex_strings(bytes(MAX_DEX_BYTES + 1))


def test_an_empty_table_has_no_string() -> None:
    assert dex_strings(write_dex([])) == ()
