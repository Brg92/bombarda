# SPDX-License-Identifier: Apache-2.0
"""The rules of an install: what is complete before it and what proves it after (ADR-0040).

`adb` answering `Success` proves nothing about the set: Android 10 installs a base without its
splits, and the app then crashes at launch (S-02).
"""

import logging
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass

from bombarda.domain.errors import InstallFailed
from bombarda.domain.identity import PackageName
from bombarda.infrastructure.platforms.android.apk import ApkManifest

_logger = logging.getLogger(__name__)

_BASE_ON_DEVICE = "base.apk"
# Installing takes longer than copying: the package is verified and may be compiled.
_FIXED_SECONDS = 120.0
_SLOWEST_BYTES_PER_SECOND = 4 * 1024 * 1024

_REASON = re.compile(r"INSTALL(?:_PARSE)?_FAILED_[A-Z0-9_]+")
_REASONS = {
    "INSTALL_FAILED_MISSING_SPLIT": "the set lacks a split that the app requires on this device",
    "INSTALL_FAILED_INVALID_APK": "the files do not make one valid app",
    "INSTALL_FAILED_NO_MATCHING_ABIS": "the app has no native code for the CPU of the device",
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": (
        "the installed app of the same name is signed with another key: uninstall it first, "
        "which deletes its data"
    ),
    "INSTALL_FAILED_VERSION_DOWNGRADE": "a newer version of the app is already installed",
    "INSTALL_FAILED_OLDER_SDK": "the app needs a newer Android than the device has",
    "INSTALL_PARSE_FAILED_NOT_APK": "a file is not a valid APK: it may be truncated or damaged",
    "INSTALL_FAILED_USER_RESTRICTED": (
        'the device refused the install: enable "Install via USB" in the developer options and '
        "accept the request on its screen"
    ),
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": "the device has not enough free storage",
}
# What the one code `INSTALL_FAILED_INVALID_APK` stands for.
_INVALID_APK_CAUSES = {
    "must include a base package": "the set has no base APK",
    "was defined multiple times": "the set holds the same split twice",
    "inconsistent with": "the files of the set are of different versions",
    "signatures are inconsistent": "the files of the set are signed with different keys",
}


@dataclass(frozen=True)
class InstallSet:
    """A set of files that is complete as far as its manifests tell."""

    package: PackageName
    version_code: int
    splits: frozenset[str]


def check_complete(manifests: Sequence[ApkManifest]) -> InstallSet:
    """Refuse files that do not make one whole app, naming what is wrong.

    The `requiredSplitTypes` check covers the splits for the CPU and the screen density. It does
    not see a language split, a feature or an asset pack that is missing.
    """
    names = Counter(manifest.path.name for manifest in manifests)
    if repeated := sorted(name for name, count in names.items() if count > 1):
        raise InstallFailed(
            f"two files are named {', '.join(repeated)}: adb would install only one of them"
        )
    packages = {manifest.package.value for manifest in manifests}
    if len(packages) != 1:
        raise InstallFailed(f"the files are of different apps: {', '.join(sorted(packages))}")
    versions = {manifest.version_code for manifest in manifests}
    if len(versions) != 1:
        found = ", ".join(str(version) for version in sorted(versions))
        raise InstallFailed(f"the files are of different versions: version codes {found}")
    bases = [manifest.path.name for manifest in manifests if manifest.split is None]
    if not bases:
        raise InstallFailed("there is no base APK: every file is a split")
    if len(bases) > 1:
        raise InstallFailed(f"more than one file is a base APK: {', '.join(sorted(bases))}")
    splits = Counter(manifest.split for manifest in manifests if manifest.split is not None)
    if repeated := sorted(split for split, count in splits.items() if count > 1):
        raise InstallFailed(f"the split {', '.join(repeated)} is in more than one file")
    required = frozenset[str]().union(*(m.required_split_types for m in manifests))
    provided = frozenset[str]().union(*(m.split_types for m in manifests))
    if missing := sorted(required - provided):
        raise InstallFailed(
            f"the set is incomplete: no file is a split of type {', '.join(missing)}"
        )
    return InstallSet(manifests[0].package, manifests[0].version_code, frozenset(splits))


def install_timeout(total_bytes: int) -> float:
    """How many seconds an install of this size may take."""
    return _FIXED_SECONDS + total_bytes / _SLOWEST_BYTES_PER_SECOND


def check_install_output(exit_code: int, output: str) -> None:
    """Read what `adb install-multiple` said, and raise `InstallFailed` unless it succeeded."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    if exit_code == 0 and "Success" in lines:
        return
    _logger.warning("adb install failed with exit code %d: %s", exit_code, output.strip())
    reason = _REASON.search(output)
    if reason is None:
        said = lines[-1] if lines else f"exit code {exit_code}"
        raise InstallFailed(f"adb could not install the app: {said}")
    code = reason[0]
    explanation = _REASONS.get(code, "the device refused the install")
    if code == "INSTALL_FAILED_INVALID_APK":
        causes = (cause for marker, cause in _INVALID_APK_CAUSES.items() if marker in output)
        explanation = next(causes, explanation)
    raise InstallFailed(f"{explanation} ({code})")


def check_installed(expected: InstallSet, paths: Sequence[str], version_code: int | None) -> None:
    """Compare what `pm path` and the package dump report with the set that was installed.

    Only names and the version are compared, not the content of the files.
    """
    wanted = {_BASE_ON_DEVICE} | {f"split_{split}.apk" for split in expected.splits}
    held = {path.rpartition("/")[2] for path in paths}
    if missing := sorted(wanted - held):
        raise InstallFailed(
            f"adb reported success, but the device does not hold {', '.join(missing)} "
            f"of {expected.package.value}"
        )
    if version_code != expected.version_code:
        raise InstallFailed(
            f"adb reported success, but {expected.package.value} has version code "
            f"{version_code} on the device instead of {expected.version_code}"
        )
