# SPDX-License-Identifier: Apache-2.0
"""A tiny protobuf encoder and the messages of a `toc.pb`, for the tests only.

The field numbers are those of bundletool 1.18.3, as in `toc.py`.
"""

import zipfile
from collections.abc import Mapping, Sequence
from pathlib import Path

INSTALL_TIME, ON_DEMAND, FAST_FOLLOW = 1, 2, 3
ABI_NUMBERS = {"armeabi-v7a": 2, "arm64-v8a": 3, "x86": 4, "x86_64": 5}
DPI_ALIASES = {120: 2, 160: 3, 213: 4, 240: 5, 320: 6, 480: 7, 640: 8}


def varint(value: int) -> bytes:
    out = bytearray()
    while value >= 0x80:
        out.append(value & 0x7F | 0x80)
        value >>= 7
    out.append(value)
    return bytes(out)


def field(number: int, value: int | bytes | str) -> bytes:
    """One field: a number is a varint, bytes and text are length-delimited."""
    if isinstance(value, int):
        return varint(number << 3) + varint(value)
    data = value.encode() if isinstance(value, str) else value
    return varint(number << 3 | 2) + varint(len(data)) + data


def message(*fields: bytes) -> bytes:
    return b"".join(fields)


def _choice(values: Sequence[bytes], alternatives: Sequence[bytes]) -> bytes:
    return message(*(field(1, v) for v in values), *(field(2, v) for v in alternatives))


def sdk(*minimums: int, alternatives: Sequence[int] = ()) -> bytes:
    def version(minimum: int) -> bytes:
        return field(1, field(1, minimum))

    return _choice([version(v) for v in minimums], [version(v) for v in alternatives])


def abi(*values: str, alternatives: Sequence[str] = ()) -> bytes:
    def one(name: str) -> bytes:
        return field(1, ABI_NUMBERS[name])

    return _choice([one(v) for v in values], [one(v) for v in alternatives])


def density(*values: int, alternatives: Sequence[int] = ()) -> bytes:
    def one(dpi: int) -> bytes:
        return field(1, DPI_ALIASES[dpi]) if dpi in DPI_ALIASES else field(2, dpi)

    return _choice([one(v) for v in values], [one(v) for v in alternatives])


def language(*values: str, alternatives: Sequence[str] = ()) -> bytes:
    return _choice([v.encode() for v in values], [v.encode() for v in alternatives])


def targeting(**dimensions: bytes) -> bytes:
    """An `ApkTargeting`."""
    numbers = {"abi": 1, "language": 3, "density": 4, "sdk": 5}
    return message(*(field(numbers[name], value) for name, value in dimensions.items()))


def split(path: str, master: bool = False, aimed: bytes = b"") -> bytes:
    """An `ApkDescription` of a split APK."""
    return message(field(1, aimed), field(2, path), field(3, field(2, int(master))))


def asset_slice(path: str, master: bool = True, aimed: bytes = b"") -> bytes:
    return message(field(1, aimed), field(2, path), field(7, field(2, int(master))))


def standalone(path: str, aimed: bytes = b"") -> bytes:
    return message(field(1, aimed), field(2, path), field(4, field(1, "base")))


def module(
    name: str,
    *apks: bytes,
    delivery: int | None = INSTALL_TIME,
    dependencies: Sequence[str] = (),
    condition: bytes = b"",
) -> bytes:
    """An `ApkSet`."""
    metadata = message(
        field(1, name),
        *(field(4, d) for d in dependencies),
        field(5, condition),
        field(6, delivery) if delivery is not None else b"",
    )
    return message(field(1, metadata), *(field(2, a) for a in apks))


def asset_pack(name: str, *apks: bytes, delivery: int = INSTALL_TIME, aimed: bytes = b"") -> bytes:
    """An `AssetSliceSet`."""
    metadata = message(field(1, name), field(4, delivery), field(6, aimed))
    return message(field(1, metadata), *(field(2, a) for a in apks))


def variant(*modules: bytes, number: int = 0, aimed: Mapping[int, bytes] | None = None) -> bytes:
    """A `Variant`; `aimed` maps the fields of its `VariantTargeting`."""
    about = message(*(field(n, value) for n, value in (aimed or {}).items()))
    return message(field(1, about), *(field(2, m) for m in modules), field(3, number))


def toc(*variants: bytes, asset_packs: Sequence[bytes] = ()) -> bytes:
    return message(*(field(1, v) for v in variants), *(field(3, s) for s in asset_packs))


def write_apks(path: Path, table: bytes, members: Mapping[str, bytes]) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("toc.pb", table)
        for name, content in members.items():
            archive.writestr(name, content)
    return path
