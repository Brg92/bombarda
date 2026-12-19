# SPDX-License-Identifier: Apache-2.0
"""The files of a bundletool `.apks` archive on this host. Every function blocks.

The archive is not trusted: only what the selection names is written, under its own file name, into
a folder the caller owns.
"""

import shutil
import stat
import zipfile
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath

from bombarda.domain.errors import InstallFailed
from bombarda.infrastructure.platforms.android.toc import Toc, decode_toc

_TOC = "toc.pb"
_MANIFEST = "AndroidManifest.xml"
_MAX_TOC_BYTES = 16 * 2**20
# An APK is at most 4 GiB for Android; the sizes are those the archive declares, which `zipfile`
# does not read beyond.
_MAX_APK_BYTES = 4 * 2**30
_MAX_TOTAL_BYTES = 8 * 2**30
# What the folder keeps free besides the APKs, so that the install itself does not fail on space.
_SPACE_MARGIN_BYTES = 64 * 2**20


def is_apks(path: Path) -> bool:
    """Whether the file is a zip with a `toc.pb` that is not itself an APK, whatever its name."""
    try:
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
    except (OSError, zipfile.BadZipFile):
        return False  # reading it as an APK says why
    return _TOC in names and _MANIFEST not in names


def read_toc(path: Path) -> Toc:
    try:
        with zipfile.ZipFile(path) as archive:
            if archive.getinfo(_TOC).file_size > _MAX_TOC_BYTES:
                raise InstallFailed(f"{path.name}: its toc.pb is too large")
            data = archive.read(_TOC)
    except KeyError as error:
        raise InstallFailed(f"{path.name} has no toc.pb") from error
    except (OSError, zipfile.BadZipFile) as error:
        raise InstallFailed(f"{path.name} cannot be read: {error}") from error
    return decode_toc(data)


def extract_apks(
    path: Path,
    members: Sequence[str],
    folder: Path,
    *,
    free_space: Callable[[Path], int] = lambda folder: shutil.disk_usage(folder).free,
) -> tuple[Path, ...]:
    """Write the named members of the archive into `folder`, under their file names.

    Nothing is written unless the declared sizes of the members and a margin fit in the free
    space of `folder`, which `free_space` reads.
    """
    chosen: list[tuple[zipfile.ZipInfo, Path]] = []
    try:
        with zipfile.ZipFile(path) as archive:
            total = 0
            for member in members:
                info = _entry(archive, member, path)
                total += info.file_size
                if info.file_size > _MAX_APK_BYTES or total > _MAX_TOTAL_BYTES:
                    raise InstallFailed(f"{path.name}: {member} makes the APKs too large")
                target = folder / PurePosixPath(member).name
                if any(target == other for _, other in chosen):
                    raise InstallFailed(f"{path.name}: two APKs are named {target.name}")
                chosen.append((info, target))
            needed = total + _SPACE_MARGIN_BYTES
            free = free_space(folder)
            if free < needed:
                raise InstallFailed(
                    f"{path.name}: unpacking needs {_size(needed)} of free space "
                    f"({_size(total)} of APKs and a margin), but {_size(free)} is free"
                )
            for info, target in chosen:
                with archive.open(info) as source, target.open("xb") as copy:
                    shutil.copyfileobj(source, copy)
    except (OSError, zipfile.BadZipFile) as error:
        raise InstallFailed(f"{path.name} cannot be unpacked: {error}") from error
    return tuple(target for _, target in chosen)


def _size(byte_count: int) -> str:
    """A size in MiB, or in GiB from one GiB up: the check is about gigabytes, not bytes."""
    if byte_count >= 2**30:
        return f"{byte_count / 2**30:.1f} GiB"
    return f"{byte_count / 2**20:.0f} MiB"


def _entry(archive: zipfile.ZipFile, member: str, path: Path) -> zipfile.ZipInfo:
    parts = member.split("/")
    if "\\" in member or any(part in ("", ".", "..") for part in parts):
        raise InstallFailed(f"{path.name}: unsafe path in toc.pb: {member!r}")
    if not member.endswith(".apk"):
        raise InstallFailed(f"{path.name}: {member!r} in toc.pb is not an APK")
    try:
        info = archive.getinfo(member)
    except KeyError as error:
        raise InstallFailed(
            f"{path.name}: toc.pb names {member}, which the archive does not hold"
        ) from error
    if stat.S_ISLNK(info.external_attr >> 16):
        raise InstallFailed(f"{path.name}: {member} is a symbolic link")
    return info
