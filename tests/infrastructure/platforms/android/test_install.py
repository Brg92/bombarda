# SPDX-License-Identifier: Apache-2.0
"""The rules of an install; the `adb` lines are the ones recorded by spike S-02."""

from collections.abc import Sequence
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import InstallFailed
from bombarda.domain.identity import PackageName
from bombarda.infrastructure.platforms.android.apk import ApkManifest
from bombarda.infrastructure.platforms.android.install import (
    InstallSet,
    check_complete,
    check_install_output,
    check_installed,
    install_timeout,
)

APP = PackageName("com.example.app")
SESSION = "adb: failed to finalize session "


def apk(
    name: str,
    split: str | None = None,
    package: str = "com.example.app",
    version: int = 1,
    types: Sequence[str] = (),
    required: Sequence[str] = (),
) -> ApkManifest:
    return ApkManifest(
        path=Path(name),
        package=PackageName(package),
        version_code=version,
        split=split,
        split_types=frozenset(types),
        required_split_types=frozenset(required),
    )


BASE = apk("base.apk", required=["base__abi", "base__density"])
ABI = apk("abi.apk", "config.x86_64", types=["base__abi"])
DENSITY = apk("density.apk", "config.xxhdpi", types=["base__density"])


def test_accepts_a_single_apk() -> None:
    assert check_complete([apk("app.apk")]) == InstallSet(APP, 1, frozenset())


def test_accepts_a_set_that_provides_every_required_type() -> None:
    feature = apk("f.apk", "feature", types=["feature__module"], required=["feature__abi"])
    feature_abi = apk("fa.apk", "feature.config.x86_64", types=["feature__abi"])

    complete = check_complete([DENSITY, BASE, ABI, feature, feature_abi])

    assert complete.splits == {
        "config.x86_64",
        "config.xxhdpi",
        "feature",
        "feature.config.x86_64",
    }


@pytest.mark.parametrize(
    ("files", "reason"),
    [
        ([BASE, ABI], "incomplete: no file is a split of type base__density"),
        ([BASE], "split of type base__abi, base__density"),
        ([ABI, DENSITY], "there is no base APK"),
        ([apk("a.apk"), apk("b.apk")], r"more than one file is a base APK: a\.apk, b\.apk"),
        ([apk("a.apk"), apk("b.apk", "x", package="com.other.app")], "of different apps"),
        ([apk("a.apk"), apk("b.apk", "x", version=2)], "version codes 1, 2"),
        ([apk("a.apk"), apk("b.apk", "x"), apk("c.apk", "x")], "split x is in more than one"),
        ([apk("one/a.apk"), apk("two/a.apk", "x")], r"two files are named a\.apk"),
    ],
)
def test_refuses_files_that_do_not_make_one_app(files: list[ApkManifest], reason: str) -> None:
    with pytest.raises(InstallFailed, match=reason):
        check_complete(files)


@given(st.permutations([BASE, ABI, DENSITY]), st.integers(0, 2))
def test_every_required_split_counts_in_any_order(files: list[ApkManifest], dropped: int) -> None:
    kept = files[:dropped] + files[dropped + 1 :]

    assert check_complete(files).splits == {"config.x86_64", "config.xxhdpi"}
    with pytest.raises(InstallFailed):
        check_complete(kept)


@pytest.mark.parametrize("output", ["Success\n", "Performing Streamed Install\nSuccess\r\n"])
def test_accepts_the_success_of_adb(output: str) -> None:
    check_install_output(0, output)


@pytest.mark.parametrize(
    ("said", "reason"),
    [
        (
            "Failure [INSTALL_FAILED_MISSING_SPLIT: Missing split for dev.spike.s02]",
            r"lacks a split.*\(INSTALL_FAILED_MISSING_SPLIT\)",
        ),
        (
            "Failure [INSTALL_FAILED_INVALID_APK: Full install must include a base package]",
            "no base APK",
        ),
        (
            "Failure [INSTALL_FAILED_INVALID_APK: Split config.arm64_v8a was defined multiple "
            "times]",
            "same split twice",
        ),
        (
            "Failure [INSTALL_FAILED_INVALID_APK: <session>/base-xxhdpi_2.apk version code 2 "
            "inconsistent with 1]",
            "different versions",
        ),
        (
            "Failure [INSTALL_FAILED_INVALID_APK: android.content.pm.parsing.ApkLite@682c905 "
            "signatures are inconsistent]",
            "different keys",
        ),
        ("Failure [INSTALL_FAILED_INVALID_APK: something new]", "do not make one valid app"),
        (
            "Failure [INSTALL_FAILED_NO_MATCHING_ABIS: Failed to extract native libraries, "
            "res=-113]",
            "no native code for the CPU",
        ),
        (
            "Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: Package dev.spike.s02 signatures do "
            "not match previously installed version; ignoring!]",
            "signed with another key.*deletes its data",
        ),
        (
            "Failure [INSTALL_FAILED_VERSION_DOWNGRADE: Downgrade detected: Update version code "
            "1 is older than current 2]",
            "newer version",
        ),
        (
            "Failure [INSTALL_FAILED_OLDER_SDK: Failed parse during installPackageLI: "
            "<session>/base.apk (at Binary XML file line #0): Requires newer sdk version #32 "
            "(current version is #29)]",
            "newer Android",
        ),
        (
            "Failure [INSTALL_PARSE_FAILED_NOT_APK: Failed to parse <session>/broken.apk]",
            "not a valid APK",
        ),
        ("Failure [INSTALL_FAILED_USER_RESTRICTED: Install canceled by user]", "Install via USB"),
        ("Failure [INSTALL_FAILED_INSUFFICIENT_STORAGE]", "free storage"),
        (
            "Failure [INSTALL_FAILED_TEST_ONLY: installPackageLI]",
            r"refused the install \(INSTALL_FAILED_TEST_ONLY\)",
        ),
    ],
)
def test_says_why_the_device_refused(
    said: str, reason: str, caplog: pytest.LogCaptureFixture
) -> None:
    with pytest.raises(InstallFailed, match=reason):
        check_install_output(1, SESSION + said)

    assert said in caplog.text  # the line of `adb` is kept for the log


@pytest.mark.parametrize(
    ("exit_code", "output", "reason"),
    [
        (1, 'adb: failed to stat "x.apk": No such file\n', "failed to stat"),
        (0, "", "exit code 0"),
        (1, "Success\n", "Success"),
    ],
)
def test_anything_else_than_success_is_a_failure(exit_code: int, output: str, reason: str) -> None:
    with pytest.raises(InstallFailed, match=reason):
        check_install_output(exit_code, output)


@given(st.integers(), st.text())
def test_only_exit_code_zero_with_a_success_line_succeeds(exit_code: int, output: str) -> None:
    succeeded = exit_code == 0 and "Success" in [line.strip() for line in output.splitlines()]

    try:
        check_install_output(exit_code, output)
    except InstallFailed:
        assert not succeeded
    else:
        assert succeeded


EXPECTED = InstallSet(APP, 7, frozenset({"config.xxhdpi", "feature"}))
HELD = ["/d/base.apk", "/d/split_config.xxhdpi.apk", "/d/split_feature.apk"]


def test_accepts_a_device_that_holds_the_set() -> None:
    check_installed(EXPECTED, HELD, 7)


@pytest.mark.parametrize("left_out", range(3))
def test_refuses_a_device_that_lacks_a_file(left_out: int) -> None:
    paths = HELD[:left_out] + HELD[left_out + 1 :]

    with pytest.raises(InstallFailed, match=f"does not hold {Path(HELD[left_out]).name}"):
        check_installed(EXPECTED, paths, 7)


@pytest.mark.parametrize("version", [6, None])
def test_refuses_another_version_on_the_device(version: int | None) -> None:
    with pytest.raises(InstallFailed, match=f"version code {version} on the device instead of 7"):
        check_installed(EXPECTED, HELD, version)


def test_a_larger_install_may_take_longer() -> None:
    assert install_timeout(0) == 120.0
    assert install_timeout(955 * 1024 * 1024) > 300.0
