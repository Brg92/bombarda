# SPDX-License-Identifier: Apache-2.0
"""The `StaticAnalyzer` of Android: what an app declares, read from its files (ADR-0047).

Each manifest is read with `aapt2 dump xmltree`, the names of the files with `zipfile`, and the
string tables of the DEX files with `dex.py`. Every file of the artifact is read: the base and its
splits. Nothing is run on a device.
"""

import logging
import re
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypeVar

from bombarda.domain.app_metadata import AppMetadata, EntryPoint
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import AnalysisFailed, InvariantViolation, PortError
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentName
from bombarda.domain.ports import StaticAnalyzer
from bombarda.infrastructure.platforms.android.dex import (
    MAX_DEX_BYTES,
    MAX_STRINGS,
    DexTooLarge,
    MalformedDex,
    dex_strings,
)
from bombarda.infrastructure.platforms.android.manifest import (
    DeclaredManifest,
    ManifestError,
    code_namespaces,
    read_manifest,
    string_references,
    target_api_level,
)
from bombarda.infrastructure.platforms.android.resources import default_values
from bombarda.infrastructure.platforms.android.sdk import find_aapt2
from bombarda.infrastructure.platforms.android.stacks import (
    DexMark,
    StackSignals,
    detect_stacks,
    dex_marks,
)
from bombarda.infrastructure.platforms.android.transport.process import run_blocking
from bombarda.infrastructure.platforms.android.xmltree import (
    MalformedXmlTree,
    XmlElement,
    parse_xmltree,
)

_logger = logging.getLogger(__name__)
_T = TypeVar("_T")

_MANIFEST = "AndroidManifest.xml"
_DEX = re.compile(r"classes(\d*)\.dex")
_NATIVE_LIBRARY = re.compile(r"lib/[^/]+/([^/]+\.so)")


class Aapt2Dumper(Protocol):
    """The blocking calls this needs. `Aapt2Transport` makes them."""

    def dump_manifest(self, aapt2: str, apk: Path) -> str: ...

    def dump_resources(self, aapt2: str, apk: Path) -> str: ...


@dataclass(frozen=True)
class AnalysisLimits:
    """What is read at most from hostile or very large files (ADR-0047)."""

    dex_bytes: int = MAX_DEX_BYTES  # one DEX; beyond it, its signals are skipped
    dex_strings: int = MAX_STRINGS  # one DEX; beyond it, its signals are skipped
    read_bytes: int = 2**30  # DEX bytes read for the whole artifact; the rest is skipped
    entries: int = 200_000  # entries of one zip; beyond it, the analysis fails


@dataclass(frozen=True)
class _Archive:
    path: Path
    names: tuple[str, ...]


class AndroidStaticAnalyzer(StaticAnalyzer):
    """Making it looks for no binary and starts no process."""

    def __init__(
        self,
        dumper: Aapt2Dumper,
        locate: Callable[[], str | None] = find_aapt2,
        limits: AnalysisLimits | None = None,
    ) -> None:
        self._dumper = dumper
        self._locate = locate
        self._limits = limits or AnalysisLimits()

    async def analyze(self, artifact: AppArtifact) -> AppMetadata:
        return await run_blocking(self._analyze, artifact)

    def _analyze(self, artifact: AppArtifact) -> AppMetadata:
        archives = [self._archive(path) for path in (artifact.base, *artifact.splits)]
        aapt2 = self._locate()
        if aapt2 is None:
            raise AnalysisFailed(
                "aapt2 was not found: install the Android SDK build-tools and set ANDROID_HOME, "
                "or run `bombarda doctor`"
            )
        roots = [self._manifest(aapt2, archive.path) for archive in archives]
        target = _described(archives[0].path, lambda: target_api_level(roots[0]))
        resources = self._resources(aapt2, archives, roots)
        declared = [
            _described(archive.path, lambda root=root: read_manifest(root, resources, target))
            for archive, root in zip(archives, roots, strict=True)
        ]
        _check_split_set(archives, declared)
        for archive, manifest in zip(archives, declared, strict=True):
            if manifest.dropped:
                _logger.warning(
                    "%s: values that could not be resolved were left out: %s",
                    _one_line(archive.path.name),
                    _one_line("; ".join(manifest.dropped)),
                )
        files = frozenset(name for archive in archives for name in archive.names)
        libraries = frozenset(
            match[1] for name in files if (match := _NATIVE_LIBRARY.fullmatch(name))
        )
        base = declared[0]
        signals = StackSignals(
            files=files,
            native_libraries=libraries,
            dex_marks=self._dex_marks(archives),
            activities=sum(manifest.activities for manifest in declared),
        )
        classes = [m.application_class for m in declared if m.application_class]
        classes += [launcher for manifest in declared for launcher in manifest.launchers]
        try:
            return AppMetadata(
                package=PackageName(base.package),
                version_name=base.version_name,
                version_code=base.version_code,
                target_api_level=target,
                debuggable=base.debuggable,
                entry_points=_entry_points(archives, declared),
                permissions=tuple(
                    sorted({p for manifest in declared for p in manifest.permissions})
                ),
                ui_stacks=detect_stacks(signals),
                native_libraries=tuple(sorted(libraries)),
                namespaces=code_namespaces(base.package, classes),
            )
        except InvariantViolation as error:
            raise _failure(archives[0].path, str(error)) from error

    def _archive(self, path: Path) -> _Archive:
        name = _one_line(path.name)
        try:
            with zipfile.ZipFile(path) as archive:
                names = tuple(archive.namelist())
        except FileNotFoundError as error:
            raise AnalysisFailed(f"{name}: no such file") from error
        except (OSError, zipfile.BadZipFile, ValueError) as error:
            raise AnalysisFailed(f"{name} is not an APK: {_one_line(str(error))}") from error
        if len(names) > self._limits.entries:
            raise AnalysisFailed(
                f"{name} has {len(names)} entries, more than {self._limits.entries}"
            )
        if _MANIFEST not in names:
            if "toc.pb" in names:
                raise AnalysisFailed(
                    f"{name} is a set of APKs (.apks), which cannot be analyzed without a "
                    "device: analyze the files the device has after the install"
                )
            raise AnalysisFailed(f"{name} is not an APK: it has no {_MANIFEST}")
        return _Archive(path, names)

    def _manifest(self, aapt2: str, path: Path) -> XmlElement:
        try:
            output = self._dumper.dump_manifest(aapt2, path)
        except PortError as error:
            raise AnalysisFailed(_one_line(str(error))) from error
        try:
            return parse_xmltree(output)
        except MalformedXmlTree as error:
            raise _unreadable(path, str(error)) from error

    def _resources(
        self, aapt2: str, archives: list[_Archive], roots: list[XmlElement]
    ) -> Mapping[int, str]:
        """The default values of the resources the manifests refer to, if any."""
        referring = [a for a, root in zip(archives, roots, strict=True) if string_references(root)]
        if not referring:
            return {}
        values: dict[int, str] = {}
        for archive in dict.fromkeys([archives[0], *referring]):
            try:
                output = self._dumper.dump_resources(aapt2, archive.path)
            except PortError as error:
                raise AnalysisFailed(_one_line(str(error))) from error
            for resource, value in default_values(output).items():
                values.setdefault(resource, value)
        return values

    def _dex_marks(self, archives: list[_Archive]) -> frozenset[DexMark]:
        marks: set[DexMark] = set()
        budget = self._limits.read_bytes
        for archive in archives:
            dex_names = sorted((n for n in archive.names if _DEX.fullmatch(n)), key=_dex_order)
            for name in dex_names:
                where = f"{_one_line(name)} of {_one_line(archive.path.name)}"
                limit = min(self._limits.dex_bytes, budget)
                data = self._read_dex(archive.path, name, limit)
                if data is None:
                    if limit < self._limits.dex_bytes:
                        _logger.warning("%s skipped: the artifact read limit is reached", where)
                        budget = 0
                    else:
                        _logger.warning("%s skipped: larger than %d bytes", where, limit)
                    continue
                budget -= len(data)
                try:
                    strings = dex_strings(data, self._limits.dex_strings)
                except DexTooLarge as error:
                    _logger.warning("%s skipped: %s", where, error)
                    continue
                except MalformedDex as error:
                    raise AnalysisFailed(f"{where} is not a valid DEX file: {error}") from error
                marks |= dex_marks(strings)
        return frozenset(marks)

    def _read_dex(self, path: Path, name: str, limit: int) -> bytes | None:
        """The bytes of one DEX file, or None beyond `limit`. A lying zip header costs no more."""
        try:
            with zipfile.ZipFile(path) as archive:
                if archive.getinfo(name).file_size > limit:
                    return None
                with archive.open(name) as entry:
                    data = entry.read(limit + 1)
        except (
            OSError,
            zipfile.BadZipFile,
            ValueError,
            NotImplementedError,
            RuntimeError,
        ) as error:
            raise _failure(path, f"{name} cannot be read: {error}") from error
        return None if len(data) > limit else data


def _described(path: Path, read: Callable[[], _T]) -> _T:
    try:
        return read()
    except ManifestError as error:
        raise _unreadable(path, str(error)) from error


def _check_split_set(archives: list[_Archive], declared: list[DeclaredManifest]) -> None:
    base = declared[0]
    if base.split is not None:
        raise AnalysisFailed(
            f"{_one_line(archives[0].path.name)} is the split {_one_line(base.split)!r}, "
            "not a base APK"
        )
    for archive, manifest in zip(archives[1:], declared[1:], strict=True):
        name = _one_line(archive.path.name)
        if manifest.package != base.package:
            raise AnalysisFailed(
                f"{name} belongs to {_one_line(manifest.package)}, not to {base.package}"
            )
        if manifest.split is None:
            raise AnalysisFailed(f"{name} is a second base APK, not a split")


def _entry_points(
    archives: list[_Archive], declared: list[DeclaredManifest]
) -> tuple[EntryPoint, ...]:
    """The components of every file, each once.

    A feature split may declare again a component of the base. The first declaration, in the order
    of the artifact with the base first, is kept; one that differs is logged.
    """
    kept: dict[ComponentName, tuple[Path, EntryPoint]] = {}
    for archive, manifest in zip(archives, declared, strict=True):
        for entry_point in manifest.entry_points:
            component = entry_point.component
            if component not in kept:
                kept[component] = (archive.path, entry_point)
            elif kept[component][1] != entry_point:
                _logger.warning(
                    "%s is declared differently in %s and %s: the first is kept",
                    _one_line(component.class_name),
                    _one_line(kept[component][0].name),
                    _one_line(archive.path.name),
                )
    return tuple(
        sorted(
            (entry_point for _, entry_point in kept.values()),
            key=lambda e: (e.component.class_name, e.component.kind.value),
        )
    )


def _unreadable(path: Path, reason: str) -> AnalysisFailed:
    name = _one_line(path.name)
    return AnalysisFailed(f"the manifest of {name} cannot be read: {_one_line(reason)}")


def _failure(path: Path, reason: str) -> AnalysisFailed:
    return AnalysisFailed(f"{_one_line(path.name)} cannot be analyzed: {_one_line(reason)}")


def _dex_order(name: str) -> int:
    """`classes.dex` first, then `classes2.dex`, `classes3.dex`…"""
    match = _DEX.fullmatch(name)
    return int(match[1] or 1) if match else 0


def _one_line(text: str) -> str:
    """Escape what would break a message over lines or cannot be printed.

    The same as `config.one_line`, which this layer cannot import (M3-18 consolidates them).
    """
    return "".join(
        character if character.isprintable() else character.encode("unicode_escape").decode()
        for character in text
    )
