# SPDX-License-Identifier: Apache-2.0
"""What the selection of splits needs to know about a device.

It is read as `bundletool get-device-spec` 1.18.3 reads it: the SDK from the properties, ABIs and
locales from `am get-config`, the density from the properties or else from `wm density`.
"""

import re
from collections.abc import Mapping
from dataclasses import dataclass

from bombarda.domain.errors import InstallFailed
from bombarda.infrastructure.platforms.android.toc import language_code

_DENSITY_PROPERTIES = ("ro.sf.lcd_density", "qemu.sf.lcd_density")
_PHYSICAL_DENSITY = re.compile(r"^Physical density:\s*([0-9]+)\s*$", re.MULTILINE)
_DEFAULT_LOCALE = "en-US"
# `en`, `en-rUS`, `es-r419` or `b+sr+Latn`; `car` is a UI mode, not a language.
_LOCALE = r"(?:b\+[A-Za-z0-9+]+|(?!car(?:[-,]|$))[a-z]{2,3}(?:-r(?:[A-Z]{2}|[0-9]{3}))?)"
_LOCALES = re.compile(rf"(?:mcc[0-9]+-)?(?:mnc[0-9]+-)?({_LOCALE}(?:,{_LOCALE})*)(?=-|$)")


@dataclass(frozen=True)
class DeviceSpec:
    sdk: int
    abis: tuple[str, ...]  # the preferred one first
    density: int
    languages: frozenset[str]


def property_density(properties: Mapping[str, str]) -> int | None:
    """The density the properties name, if they do."""
    for name in _DENSITY_PROPERTIES:
        value = properties.get(name, "")
        if value.isdecimal() and int(value) > 0:
            return int(value)
    return None


def parse_device_spec(
    properties: Mapping[str, str], configuration: str, wm_density: str = ""
) -> DeviceSpec:
    """Put together `getprop`, `am get-config` and, if no property names it, `wm density`."""
    lines = dict(
        line.split(": ", 1) for line in configuration.replace("\r", "").split("\n") if ": " in line
    )
    abis = lines.get("abi") or properties.get("ro.product.cpu.abilist", "")
    spec_abis = tuple(abi for abi in abis.strip().split(",") if abi)
    if not spec_abis:
        raise InstallFailed("the device does not say which ABIs it runs")
    density = property_density(properties)
    if density is None:
        physical = _PHYSICAL_DENSITY.search(wm_density.replace("\r", ""))
        if physical is None:
            raise InstallFailed("the device does not say its screen density")
        density = int(physical[1])
    return DeviceSpec(
        sdk=_sdk(properties),
        abis=spec_abis,
        density=density,
        languages=_languages(lines.get("config", ""), properties),
    )


def _sdk(properties: Mapping[str, str]) -> int:
    value = properties.get("ro.build.version.sdk", "")
    if not value.isdecimal():
        raise InstallFailed("the device does not say its SDK version")
    preview = properties.get("ro.build.version.codename", "REL") != "REL"
    return int(value) + preview  # a preview counts as the version it is becoming


def _languages(config: str, properties: Mapping[str, str]) -> frozenset[str]:
    found = _LOCALES.match(config.strip())
    if found is None:
        tag = (
            properties.get("persist.sys.locale")
            or properties.get("ro.product.locale")
            or _DEFAULT_LOCALE
        )
        return frozenset({language_code(tag)})
    return frozenset(
        language_code(entry.split("+")[1] if entry.startswith("b+") else entry)
        for entry in found[1].split(",")
    )
