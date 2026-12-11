# SPDX-License-Identifier: Apache-2.0
"""The `toc.pb` of a bundletool `.apks` archive (ADR-0009, ADR-0041).

Every field number is pinned here to bundletool 1.18.3:
https://github.com/google/bundletool/tree/1.18.3/src/main/proto
(`commands.proto` and `targeting.proto`). Only what the selection needs is read. Whatever narrows
the choice of an APK in a way that is not known here is refused, wherever it is in the archive.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import Generic, TypeVar

from bombarda.domain.errors import InstallFailed
from bombarda.infrastructure.platforms.android.wire import (
    BYTES,
    VARINT,
    Field,
    MalformedMessage,
    read_message,
)

_T = TypeVar("_T", int, str)

# BuildApksResult
_VARIANT, _ASSET_SLICE_SET = 1, 3
# Variant
_VARIANT_TARGETING, _APK_SET, _VARIANT_NUMBER = 1, 2, 3
# ApkSet and AssetSliceSet
_MODULE_METADATA, _APK_DESCRIPTION = 1, 2
# ModuleMetadata
_NAME, _DEPENDENCIES, _MODULE_TARGETING, _DELIVERY_TYPE = 1, 4, 5, 6
# AssetModuleMetadata
_ASSET_DELIVERY_TYPE, _ASSET_TARGETING = 4, 6
# ApkDescription
_APK_TARGETING, _PATH, _SPLIT_APK, _STANDALONE_APK = 1, 2, 3, 4
_INSTANT_APK, _SYSTEM_APK, _ASSET_SLICE, _APEX_APK, _ARCHIVED_APK = 5, 6, 7, 8, 9
# SplitApkMetadata
_IS_MASTER_SPLIT = 2
# Every targeting with a choice: what it matches and what its sibling APKs match.
_VALUE, _ALTERNATIVES = 1, 2
# SdkVersion, `Int32Value`, Abi, ScreenDensity
_MIN, _INT_VALUE, _ABI_ALIAS, _DENSITY_ALIAS, _DENSITY_DPI = 1, 1, 1, 1, 2

# VariantTargeting
_VARIANT_SDK, _VARIANT_ABI, _VARIANT_DENSITY = 1, 2, 3
_VARIANT_DIMENSIONS: Mapping[int, str] = {
    4: "multiple ABIs",
    5: "texture compression format",
    6: "SDK runtime",
}
# ApkTargeting
_APK_ABI, _APK_LANGUAGE, _APK_DENSITY, _APK_SDK = 1, 3, 4, 5
_APK_DIMENSIONS: Mapping[int, str] = {
    6: "texture compression format",
    7: "multiple ABIs",
    8: "sanitizer",
    9: "device tier",
    10: "country set",
    11: "device group",
}

_ABIS = {
    1: "armeabi",
    2: "armeabi-v7a",
    3: "arm64-v8a",
    4: "x86",
    5: "x86_64",
    6: "mips",
    7: "mips64",
    8: "riscv64",
}
# `DensityAlias`; 0 is unspecified and 1 is `nodpi`, which no split is made for.
_DENSITIES = {2: 120, 3: 160, 4: 213, 5: 240, 6: 320, 7: 480, 8: 640}
_INSTALL_TIME, _ON_DEMAND, _FAST_FOLLOW = 1, 2, 3
# Java and Android keep writing the old codes of three languages.
_LANGUAGE_CODES = {"iw": "he", "in": "id", "ji": "yi"}
_BASE = "base"


@dataclass(frozen=True)
class Dimension(Generic[_T]):
    """One way APKs differ: the values this one is for and those of its siblings."""

    values: frozenset[_T]
    alternatives: frozenset[_T]

    def __bool__(self) -> bool:
        return bool(self.values or self.alternatives)


@dataclass(frozen=True)
class Targeting:
    sdk: Dimension[int]  # the minimum SDK
    abi: Dimension[str]
    density: Dimension[int]
    language: Dimension[str]


class ApkKind(Enum):
    SPLIT = "split"
    STANDALONE = "standalone"
    INSTANT = "instant"
    ASSET_SLICE = "asset slice"


@dataclass(frozen=True)
class Apk:
    path: str  # inside the archive
    kind: ApkKind
    master: bool  # the split of a module that every device takes
    targeting: Targeting


@dataclass(frozen=True)
class Module:
    """A module of a variant, or an asset pack."""

    name: str
    install_time: bool
    dependencies: tuple[str, ...]
    apks: tuple[Apk, ...]


@dataclass(frozen=True)
class Variant:
    number: int
    targeting: Targeting
    modules: tuple[Module, ...]


@dataclass(frozen=True)
class Toc:
    variants: tuple[Variant, ...]
    asset_packs: tuple[Module, ...]


def language_code(tag: str) -> str:
    """The language of a locale tag, written in one way."""
    code = tag.replace("_", "-").split("-")[0].lower()
    return _LANGUAGE_CODES.get(code, code)


def decode_toc(data: bytes) -> Toc:
    """Read a `toc.pb`, or raise `InstallFailed` for one that cannot be selected from."""
    try:
        result = _Message(data)
        return Toc(
            variants=tuple(_variant(_Message(v)) for v in result.repeated(_VARIANT)),
            asset_packs=tuple(_asset_pack(_Message(s)) for s in result.repeated(_ASSET_SLICE_SET)),
        )
    except (MalformedMessage, UnicodeDecodeError) as error:
        raise InstallFailed(f"the toc.pb of the archive is damaged: {error}") from error


class _Message:
    def __init__(self, data: bytes) -> None:
        self._fields: dict[int, list[Field]] = {}
        for field in read_message(data):
            self._fields.setdefault(field.number, []).append(field)

    def repeated(self, number: int) -> list[bytes]:
        return [_bytes(field) for field in self._fields.get(number, ())]

    def message(self, number: int) -> "_Message":
        """A singular message: written in several parts, they add up."""
        return _Message(b"".join(self.repeated(number)))

    def integer(self, number: int) -> int:
        values = [_integer(field) for field in self._fields.get(number, ())]
        return values[-1] if values else 0

    def text(self, number: int) -> str:
        values = self.repeated(number)
        return values[-1].decode("utf-8") if values else ""

    def has(self, number: int) -> bool:
        return number in self._fields

    def given(self) -> set[int]:
        """The fields that say something: an empty message or string does not."""
        return {
            number
            for number, fields in self._fields.items()
            if any(field.value != b"" for field in fields)
        }


def _bytes(field: Field) -> bytes:
    if field.wire_type != BYTES or not isinstance(field.value, bytes):
        raise MalformedMessage(f"field {field.number} has the wrong wire type")
    return field.value


def _integer(field: Field) -> int:
    if field.wire_type != VARINT or not isinstance(field.value, int):
        raise MalformedMessage(f"field {field.number} has the wrong wire type")
    return field.value


def _only(message: _Message, known: set[int], names: Mapping[int, str], what: str) -> None:
    """Refuse a targeting that says more than is known."""
    for number in sorted(message.given() - known):
        name = names.get(number, f"an unknown dimension (field {number} of {what})")
        raise InstallFailed(
            f"the archive is targeted by {name}, which is not supported: "
            "only SDK version, ABI, screen density and language are"
        )


def _sdk(message: _Message) -> int:
    _only(message, {_MIN}, {}, "SdkVersion")
    minimum = message.message(_MIN)
    _only(minimum, {_INT_VALUE}, {}, "Int32Value")
    return minimum.integer(_INT_VALUE)


def _abi(message: _Message) -> str:
    _only(message, {_ABI_ALIAS}, {}, "Abi")
    alias = message.integer(_ABI_ALIAS)
    if alias not in _ABIS:
        raise InstallFailed(f"the archive names an unknown ABI (number {alias})")
    return _ABIS[alias]


def _density(message: _Message) -> int:
    _only(message, {_DENSITY_ALIAS, _DENSITY_DPI}, {}, "ScreenDensity")
    if message.has(_DENSITY_DPI):
        return message.integer(_DENSITY_DPI)
    alias = message.integer(_DENSITY_ALIAS)
    if alias not in _DENSITIES:
        raise InstallFailed(f"the archive names an unsupported screen density (number {alias})")
    return _DENSITIES[alias]


def _sdks(message: _Message) -> Dimension[int]:
    _only(message, {_VALUE, _ALTERNATIVES}, {}, "SdkVersionTargeting")
    return Dimension(
        frozenset(_sdk(_Message(v)) for v in message.repeated(_VALUE)),
        frozenset(_sdk(_Message(v)) for v in message.repeated(_ALTERNATIVES)),
    )


def _abis(message: _Message) -> Dimension[str]:
    _only(message, {_VALUE, _ALTERNATIVES}, {}, "AbiTargeting")
    return Dimension(
        frozenset(_abi(_Message(v)) for v in message.repeated(_VALUE)),
        frozenset(_abi(_Message(v)) for v in message.repeated(_ALTERNATIVES)),
    )


def _densities(message: _Message) -> Dimension[int]:
    _only(message, {_VALUE, _ALTERNATIVES}, {}, "ScreenDensityTargeting")
    return Dimension(
        frozenset(_density(_Message(v)) for v in message.repeated(_VALUE)),
        frozenset(_density(_Message(v)) for v in message.repeated(_ALTERNATIVES)),
    )


def _languages(message: _Message) -> Dimension[str]:
    _only(message, {_VALUE, _ALTERNATIVES}, {}, "LanguageTargeting")
    return Dimension(
        frozenset(language_code(v.decode("utf-8")) for v in message.repeated(_VALUE)),
        frozenset(language_code(v.decode("utf-8")) for v in message.repeated(_ALTERNATIVES)),
    )


def _variant(variant: _Message) -> Variant:
    targeting = variant.message(_VARIANT_TARGETING)
    known = {_VARIANT_SDK, _VARIANT_ABI, _VARIANT_DENSITY}
    _only(targeting, known, _VARIANT_DIMENSIONS, "VariantTargeting")
    return Variant(
        number=variant.integer(_VARIANT_NUMBER),
        targeting=Targeting(
            sdk=_sdks(targeting.message(_VARIANT_SDK)),
            abi=_abis(targeting.message(_VARIANT_ABI)),
            density=_densities(targeting.message(_VARIANT_DENSITY)),
            language=Dimension(frozenset(), frozenset()),
        ),
        modules=tuple(_module(_Message(s)) for s in variant.repeated(_APK_SET)),
    )


def _module(apk_set: _Message) -> Module:
    metadata = apk_set.message(_MODULE_METADATA)
    name = metadata.text(_NAME)
    if metadata.message(_MODULE_TARGETING).given():
        raise InstallFailed(
            f"the module {name} is delivered on a condition, which is not supported"
        )
    apks = tuple(_apk(_Message(a)) for a in apk_set.repeated(_APK_DESCRIPTION))
    delivery = metadata.integer(_DELIVERY_TYPE)
    return Module(
        name=name,
        # A standalone APK is the whole app: its module does not say how it is delivered.
        install_time=name == _BASE or _installed_first(name, delivery),
        dependencies=tuple(v.decode("utf-8") for v in metadata.repeated(_DEPENDENCIES)),
        apks=apks,
    )


def _asset_pack(slice_set: _Message) -> Module:
    metadata = slice_set.message(_MODULE_METADATA)
    name = metadata.text(_NAME)
    apks = tuple(_apk(_Message(a)) for a in slice_set.repeated(_APK_DESCRIPTION))
    targeted = metadata.message(_ASSET_TARGETING).given() or any(
        not apk.master or apk.targeting.abi or apk.targeting.density or apk.targeting.language
        for apk in apks
    )
    if targeted:
        raise InstallFailed(f"the asset pack {name} is targeted, which is not supported")
    return Module(
        name=name,
        install_time=_installed_first(name, metadata.integer(_ASSET_DELIVERY_TYPE)),
        dependencies=(),
        apks=apks,
    )


def _installed_first(name: str, delivery: int) -> bool:
    if delivery not in (_INSTALL_TIME, _ON_DEMAND, _FAST_FOLLOW):
        raise InstallFailed(f"the archive does not say how {name} is delivered")
    return delivery == _INSTALL_TIME


def _apk(description: _Message) -> Apk:
    path = description.text(_PATH)
    targeting = description.message(_APK_TARGETING)
    known = {_APK_ABI, _APK_LANGUAGE, _APK_DENSITY, _APK_SDK}
    _only(targeting, known, _APK_DIMENSIONS, "ApkTargeting")
    kind, master = _kind(description, path)
    return Apk(
        path=path,
        kind=kind,
        master=master,
        targeting=Targeting(
            sdk=_sdks(targeting.message(_APK_SDK)),
            abi=_abis(targeting.message(_APK_ABI)),
            density=_densities(targeting.message(_APK_DENSITY)),
            language=_languages(targeting.message(_APK_LANGUAGE)),
        ),
    )


def _kind(description: _Message, path: str) -> tuple[ApkKind, bool]:
    for number, kind in ((_SPLIT_APK, ApkKind.SPLIT), (_ASSET_SLICE, ApkKind.ASSET_SLICE)):
        if description.has(number):
            return kind, bool(description.message(number).integer(_IS_MASTER_SPLIT))
    if description.has(_STANDALONE_APK):
        return ApkKind.STANDALONE, True
    if description.has(_INSTANT_APK):
        return ApkKind.INSTANT, False
    if any(description.has(n) for n in (_SYSTEM_APK, _APEX_APK, _ARCHIVED_APK)):
        raise InstallFailed(f"{path} is made for a system image, an APEX or an archived app")
    raise InstallFailed(f"{path} is an APK of an unknown kind")
