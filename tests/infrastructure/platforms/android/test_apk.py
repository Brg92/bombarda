# SPDX-License-Identifier: Apache-2.0
"""Reading APK files: outputs of `aapt2` 2.20 (build-tools 36.1.0) on the install test app."""

import contextlib
import zipfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import InstallFailed, PortError
from bombarda.domain.identity import PackageName
from bombarda.infrastructure.platforms.android.apk import (
    ApkManifest,
    ApkReader,
    check_archive,
    parse_manifest,
)
from tests.fakes.apk import FakeManifestDumper, manifest_dump, write_apk

OUTPUTS = Path(__file__).parent / "aapt2_outputs"
APP = PackageName("dev.bombarda.testapp")


def recorded(name: str) -> ApkManifest:
    text = (OUTPUTS / f"{name}.txt").read_text(encoding="utf-8")
    return parse_manifest(text, Path(f"{name}.apk"))


@pytest.mark.parametrize(
    ("name", "split", "split_types", "required"),
    [
        ("base-master", None, set[str](), {"base__abi", "base__density"}),
        ("base-x86_64", "config.x86_64", {"base__abi"}, set[str]()),
        ("base-xxhdpi", "config.xxhdpi", {"base__density"}, set[str]()),
        ("base-it", "config.it", set[str](), set[str]()),
        ("feature-master", "feature", {"feature__module"}, {"feature__abi"}),
        ("feature-x86_64", "feature.config.x86_64", {"feature__abi"}, set[str]()),
        ("universal", None, set[str](), set[str]()),
    ],
)
def test_reads_the_recorded_manifests(
    name: str, split: str | None, split_types: set[str], required: set[str]
) -> None:
    assert recorded(name) == ApkManifest(
        path=Path(f"{name}.apk"),
        package=APP,
        version_code=1,
        split=split,
        split_types=frozenset(split_types),
        required_split_types=frozenset(required),
    )


def test_reads_past_a_value_with_line_breaks_that_look_like_attributes() -> None:
    manifest = recorded("multiline-values")

    assert manifest.split is None
    assert manifest.split_types == {"a__b", "c__d"}
    assert manifest.version_code == (1 << 32) | 7


@pytest.mark.parametrize(
    ("dump", "reason"),
    [
        ("", "no manifest element"),
        ("N: android=urn (line=1)\n  E: manifest (line=1)\n", "names no package"),
        (manifest_dump(package="nodot"), "invalid package name"),
        (manifest_dump(version_code=None), "no versionCode"),
        (manifest_dump(version_code="x"), "invalid version code"),
        (manifest_dump(version_code="-1"), "invalid version code"),
        (manifest_dump(version_code=str(2**32)), "invalid version code"),
        (manifest_dump(split="a b"), "invalid split name"),
        (manifest_dump(split="a") + '    A: split="b" (Raw: "b")\n', "split is there twice"),
    ],
)
def test_refuses_a_manifest_it_cannot_read(dump: str, reason: str) -> None:
    with pytest.raises(InstallFailed, match=reason):
        parse_manifest(dump, Path("x.apk"))


names = st.from_regex(r"[a-z][a-z0-9_]{0,8}(\.[a-z][a-z0-9_]{0,8}){1,3}", fullmatch=True)
types = st.frozensets(st.from_regex(r"[a-z]{1,6}__[a-z]{1,6}", fullmatch=True), max_size=3)


@given(
    package=names,
    version=st.integers(0, 2**32 - 1),
    split=st.none() | st.from_regex(r"[a-z]{1,6}(\.[a-z0-9_]{1,8}){0,2}", fullmatch=True),
    split_types=types,
    required=types,
)
def test_reads_back_what_a_dump_holds(
    package: str,
    version: int,
    split: str | None,
    split_types: frozenset[str],
    required: frozenset[str],
) -> None:
    dump = manifest_dump(
        package=package,
        version_code=str(version),
        split=split,
        split_types=",".join(sorted(split_types)),
        required_split_types=",".join(sorted(required)),
    )

    manifest = parse_manifest(dump, Path("x.apk"))

    assert (manifest.package.value, manifest.version_code, manifest.split) == (
        package,
        version,
        split,
    )
    assert (manifest.split_types, manifest.required_split_types) == (split_types, required)


@given(st.text())
def test_any_text_is_read_or_refused(tail: str) -> None:
    with contextlib.suppress(InstallFailed):
        parse_manifest(manifest_dump() + tail, Path("x.apk"))


def test_reads_a_file_with_the_dumper(tmp_path: Path) -> None:
    apk = write_apk(tmp_path / "base.apk", manifest_dump())
    dumper = FakeManifestDumper()

    manifest = ApkReader(dumper, locate=lambda: "/sdk/aapt2").read(apk)

    assert manifest.package == APP
    assert dumper.ran_with == ["/sdk/aapt2"]


def test_says_what_to_install_when_there_is_no_aapt2(tmp_path: Path) -> None:
    apk = write_apk(tmp_path / "base.apk", manifest_dump())

    with pytest.raises(InstallFailed, match=r"aapt2 was not found.*build-tools.*doctor"):
        ApkReader(FakeManifestDumper(), locate=lambda: None).read(apk)


def test_a_failure_of_aapt2_is_a_failed_install(tmp_path: Path) -> None:
    apk = write_apk(tmp_path / "base.apk", manifest_dump())
    dumper = FakeManifestDumper(failure=PortError("aapt2 could not read base.apk: boom"))

    with pytest.raises(InstallFailed, match="boom"):
        ApkReader(dumper, locate=lambda: "aapt2").read(apk)


@pytest.mark.parametrize(
    ("name", "members", "reason"),
    [
        ("app.apks", ["toc.pb", "splits/base-master.apk"], "set of APKs"),
        ("app.xapk", ["manifest.json", "dev.bombarda.testapp.apk"], r"\.xapk and \.apkm"),
        ("app.apkm", ["info.json", "base.apk"], r"\.xapk and \.apkm"),
        ("app.zip", ["AndroidManifest.xml"], r"ends with \.apk"),
    ],
)
def test_refuses_other_archives(tmp_path: Path, name: str, members: list[str], reason: str) -> None:
    with zipfile.ZipFile(tmp_path / name, "w") as archive:
        for member in members:
            archive.writestr(member, b"")

    with pytest.raises(InstallFailed, match=reason):
        check_archive(tmp_path / name)


def test_refuses_a_file_that_is_no_archive(tmp_path: Path) -> None:
    (tmp_path / "broken.apk").write_bytes(b"\x00\xff")

    with pytest.raises(InstallFailed, match="not an APK"):
        check_archive(tmp_path / "broken.apk")


def test_refuses_a_file_that_is_not_there(tmp_path: Path) -> None:
    with pytest.raises(InstallFailed, match="no such file"):
        check_archive(tmp_path / "absent.apk")


def test_accepts_an_apk_whatever_the_case_of_its_suffix(tmp_path: Path) -> None:
    check_archive(write_apk(tmp_path / "APP.APK", manifest_dump()))
