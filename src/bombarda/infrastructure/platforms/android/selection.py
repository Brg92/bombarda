# SPDX-License-Identifier: Apache-2.0
"""Which APKs of an `.apks` archive one device takes (ADR-0041).

The rules are those of the device matchers of bundletool 1.18.3, and the tests compare the two.
"""

from collections.abc import Iterable, Sequence

from bombarda.domain.errors import InstallFailed
from bombarda.infrastructure.platforms.android.device_spec import DeviceSpec
from bombarda.infrastructure.platforms.android.toc import (
    Apk,
    ApkKind,
    Dimension,
    Module,
    Targeting,
    Toc,
    Variant,
)


def select_apks(toc: Toc, device: DeviceSpec) -> tuple[str, ...]:
    """The paths inside the archive of the APKs to install together, or `InstallFailed`."""
    variant = _variant(toc.variants, device)
    standalone = [
        apk for module in variant.modules for apk in module.apks if apk.kind is ApkKind.STANDALONE
    ]
    if standalone:
        chosen = [apk for apk in standalone if _matches(apk.targeting, device)]
        if len(chosen) != 1:
            raise _unserved(device, f"{len(chosen)} standalone APKs match it")
    else:
        chosen = [
            apk
            for module in _installed(variant.modules)
            for apk in _of_module(module, ApkKind.SPLIT, device)
        ]
    for pack in toc.asset_packs:
        if pack.install_time:
            chosen.extend(_of_module(pack, ApkKind.ASSET_SLICE, device))
    return tuple(apk.path for apk in chosen)


def best_density(device: int, available: Iterable[int]) -> int:
    """The density Android takes resources from, out of those there are."""
    best, *others = sorted(available)
    for other in others:  # ascending, so `other` is the higher of the two
        if device >= other or (device > best and (2 * best - device) * other <= device**2):
            best = other
    return best


def _variant(variants: Sequence[Variant], device: DeviceSpec) -> Variant:
    matching = [
        variant
        for variant in variants
        if _matches(variant.targeting, device)
        and any(
            apk.kind is not ApkKind.INSTANT for module in variant.modules for apk in module.apks
        )
    ]
    if not matching:
        raise _unserved(device, "no variant of the archive matches it")
    return max(matching, key=lambda v: (max(v.targeting.sdk.values, default=0), v.number))


def _installed(modules: Sequence[Module]) -> list[Module]:
    """The base, the install-time modules and what they depend on, in the order of the archive."""
    by_name = {module.name: module for module in modules}
    wanted = {module.name for module in modules if module.install_time}
    pending = list(wanted)
    while pending:
        for name in by_name[pending.pop()].dependencies:
            if name not in by_name:
                raise InstallFailed(f"the archive lacks the module {name}, which another needs")
            if name not in wanted:
                wanted.add(name)
                pending.append(name)
    return [module for module in modules if module.name in wanted]


def _of_module(module: Module, kind: ApkKind, device: DeviceSpec) -> list[Apk]:
    apks = [apk for apk in module.apks if apk.kind is kind]
    chosen = [apk for apk in apks if _matches(apk.targeting, device)]
    # A module split by ABI or density must give this device one of each.
    if any(apk.targeting.abi for apk in apks) and not any(apk.targeting.abi for apk in chosen):
        raise _unserved(device, f"the module {module.name} has no APK for its ABIs")
    if any(a.targeting.density for a in apks) and not any(a.targeting.density for a in chosen):
        raise _unserved(device, f"the module {module.name} has no APK for its screen density")
    if not chosen:
        raise _unserved(device, f"the module {module.name} has no APK for it")
    return chosen


def _matches(targeting: Targeting, device: DeviceSpec) -> bool:
    return (
        _sdk_matches(targeting.sdk, device.sdk)
        and _abi_matches(targeting.abi, device.abis)
        and _density_matches(targeting.density, device.density)
        and _language_matches(targeting.language, device.languages)
    )


def _sdk_matches(sdk: Dimension[int], device: int) -> bool:
    minimum = max(sdk.values, default=0)
    return minimum <= device and not any(minimum < other <= device for other in sdk.alternatives)


def _abi_matches(abi: Dimension[str], device: Sequence[str]) -> bool:
    if not abi:
        return True
    for name in device:  # the ABI the device prefers comes first
        if name in abi.values:
            return True
        if name in abi.alternatives:
            return False
    return not abi.values  # the fallback for a device none of the siblings is for


def _density_matches(density: Dimension[int], device: int) -> bool:
    if not density:
        return True
    return best_density(device, density.values | density.alternatives) in density.values


def _language_matches(language: Dimension[str], device: frozenset[str]) -> bool:
    if not language:
        return True
    if language.values:
        return bool(language.values & device)
    return bool(device - language.alternatives)  # the fallback for the other languages


def _unserved(device: DeviceSpec, reason: str) -> InstallFailed:
    return InstallFailed(
        f"the archive cannot serve this device (SDK {device.sdk}, {', '.join(device.abis)}, "
        f"{device.density} dpi): {reason}"
    )
