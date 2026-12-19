# SPDX-License-Identifier: Apache-2.0
"""The files of an `.apks` archive: what it is recognised by and what is written out of it."""

import stat
import zipfile
from pathlib import Path

import pytest

from bombarda.domain.errors import InstallFailed
from bombarda.infrastructure.platforms.android import apks
from bombarda.infrastructure.platforms.android.apks import extract_apks, is_apks, read_toc
from tests.fakes import toc as pb

TABLE = pb.toc(pb.variant(pb.module("base", pb.split("splits/base-master.apk", master=True))))


def archive(folder: Path, members: dict[str, bytes] | None = None, name: str = "app.apks") -> Path:
    return pb.write_apks(folder / name, TABLE, members or {"splits/base-master.apk": b"base"})


def test_is_known_by_its_content_not_its_name(tmp_path: Path) -> None:
    apk = tmp_path / "app.apks.apk"
    with zipfile.ZipFile(apk, "w") as written:
        written.writestr("AndroidManifest.xml", "x")
        written.writestr("toc.pb", "an asset of that name")
    text = tmp_path / "notes.apks"
    text.write_text("not a zip")

    assert is_apks(archive(tmp_path, name="app.zip"))
    assert not is_apks(apk)
    assert not is_apks(text)
    assert not is_apks(tmp_path / "missing.apks")


def test_reads_the_table_of_contents(tmp_path: Path) -> None:
    assert read_toc(archive(tmp_path)).variants[0].modules[0].name == "base"


def test_refuses_an_archive_without_a_table_of_contents(tmp_path: Path) -> None:
    path = tmp_path / "app.apks"
    with zipfile.ZipFile(path, "w") as written:
        written.writestr("splits/base-master.apk", b"base")

    with pytest.raises(InstallFailed, match=r"has no toc\.pb"):
        read_toc(path)


def test_refuses_a_file_that_is_no_archive(tmp_path: Path) -> None:
    with pytest.raises(InstallFailed, match="cannot be read"):
        read_toc(tmp_path / "missing.apks")


def test_refuses_a_table_of_contents_that_is_too_large(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(apks, "_MAX_TOC_BYTES", 3)

    with pytest.raises(InstallFailed, match=r"toc\.pb is too large"):
        read_toc(archive(tmp_path))


def test_writes_the_named_members_under_their_file_names(tmp_path: Path) -> None:
    members = {"splits/base-master.apk": b"base", "asset-slices/pack.apk": b"pack", "x.apk": b"no"}
    out = tmp_path / "out"
    out.mkdir()

    written = extract_apks(
        archive(tmp_path, members), ["splits/base-master.apk", "asset-slices/pack.apk"], out
    )

    assert [(path.name, path.read_bytes()) for path in written] == [
        ("base-master.apk", b"base"),
        ("pack.apk", b"pack"),
    ]
    assert sorted(out.iterdir()) == sorted(written)


@pytest.mark.parametrize(
    ("member", "reason"),
    [
        ("../escape.apk", "unsafe path"),
        ("splits/../../escape.apk", "unsafe path"),
        ("/etc/escape.apk", "unsafe path"),
        ("splits\\escape.apk", "unsafe path"),
        ("splits//escape.apk", "unsafe path"),
        ("splits/escape.sh", "is not an APK"),
        ("splits/absent.apk", "does not hold"),
    ],
)
def test_writes_nothing_for_a_path_it_does_not_trust(
    tmp_path: Path, member: str, reason: str
) -> None:
    out = tmp_path / "out"
    out.mkdir()

    with pytest.raises(InstallFailed, match=reason):
        extract_apks(archive(tmp_path, {member.replace("absent", "other"): b"x"}), [member], out)

    assert list(out.iterdir()) == []


def test_refuses_a_symbolic_link(tmp_path: Path) -> None:
    path = tmp_path / "app.apks"
    link = zipfile.ZipInfo("splits/link.apk")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(path, "w") as written:
        written.writestr(link, "/etc/passwd")

    with pytest.raises(InstallFailed, match="symbolic link"):
        extract_apks(path, ["splits/link.apk"], tmp_path)


def test_refuses_two_apks_of_one_name(tmp_path: Path) -> None:
    members = {"splits/a.apk": b"1", "standalones/a.apk": b"2"}

    with pytest.raises(InstallFailed, match=r"two APKs are named a\.apk"):
        extract_apks(archive(tmp_path, members), list(members), tmp_path)


@pytest.mark.parametrize("limit", ["_MAX_APK_BYTES", "_MAX_TOTAL_BYTES"])
def test_refuses_apks_that_are_too_large(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, limit: str
) -> None:
    monkeypatch.setattr(apks, limit, 3)

    with pytest.raises(InstallFailed, match="too large"):
        extract_apks(archive(tmp_path), ["splits/base-master.apk"], tmp_path)


_MARGIN = 64 * 2**20


def test_writes_nothing_when_the_folder_has_too_little_free_space(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    asked: list[Path] = []

    def short(folder: Path) -> int:
        asked.append(folder)
        return _MARGIN + 3  # the base APK is four bytes

    with pytest.raises(InstallFailed, match=r"app\.apks: unpacking needs 64 MiB .* 64 MiB is free"):
        extract_apks(archive(tmp_path), ["splits/base-master.apk"], out, free_space=short)

    assert asked == [out]
    assert list(out.iterdir()) == []


def test_unpacks_when_the_free_space_is_just_enough(tmp_path: Path) -> None:
    out = tmp_path / "out"
    out.mkdir()

    written = extract_apks(
        archive(tmp_path),
        ["splits/base-master.apk"],
        out,
        free_space=lambda _: _MARGIN + 4,
    )

    assert [path.read_bytes() for path in written] == [b"base"]


def test_the_space_message_gives_gibibytes_for_large_archives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(apks, "_SPACE_MARGIN_BYTES", 3 * 2**30)

    with pytest.raises(InstallFailed, match=r"needs 3\.0 GiB .*, but 1\.5 GiB is free"):
        extract_apks(
            archive(tmp_path),
            ["splits/base-master.apk"],
            tmp_path,
            free_space=lambda _: 3 * 2**29,
        )


def test_the_free_space_is_the_one_of_the_disk_by_default(tmp_path: Path) -> None:
    written = extract_apks(archive(tmp_path), ["splits/base-master.apk"], tmp_path / ".")

    assert [path.read_bytes() for path in written] == [b"base"]


def test_refuses_an_archive_that_does_not_unpack(tmp_path: Path) -> None:
    path = archive(tmp_path, {"splits/base-master.apk": b"content"})
    path.write_bytes(path.read_bytes().replace(b"content", b"CONTENT"))
    out = tmp_path / "out"
    out.mkdir()

    with pytest.raises(InstallFailed, match="cannot be unpacked"):
        extract_apks(path, ["splits/base-master.apk"], out)
