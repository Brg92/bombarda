# SPDX-License-Identifier: Apache-2.0
"""The version parsers of ADR-0038, on outputs recorded on Linux with their paths replaced."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.infrastructure.platforms.android.versions import (
    newest_first,
    parse_aapt2_version,
    parse_adb_version,
    parse_java_version,
    parse_retrace_version,
)

ADB = """\
Android Debug Bridge version 1.0.41
Version 37.0.3-16887417
Installed as /home/user/Android/Sdk/platform-tools/adb
Running on Linux 7.2.15-76070215-generic (x86_64)
"""
AAPT2 = "Android Asset Packaging Tool (aapt) 2.20-14042983\n"
JAVA_8_UBUNTU = """\
openjdk version "1.8.0_514"
OpenJDK Runtime Environment (build 1.8.0_514-8u514-b01~us1-0ubuntu1~22.04.1-b01)
OpenJDK 64-Bit Server VM (build 25.514-b01, mixed mode)
"""
JAVA_11_ZULU = """\
openjdk version "11.0.29" 2025-10-21 LTS
OpenJDK Runtime Environment Zulu11.84+17-CA (build 11.0.29+7-LTS)
OpenJDK 64-Bit Server VM Zulu11.84+17-CA (build 11.0.29+7-LTS, mixed mode)
"""
JAVA_17_UBUNTU = """\
openjdk version "17.0.21.1" 2026-11-17
OpenJDK Runtime Environment (build 17.0.21.1+2-1-22.04.1-Ubuntu)
OpenJDK 64-Bit Server VM (build 17.0.21.1+2-1-22.04.1-Ubuntu, mixed mode, sharing)
"""
JAVA_21_JBR = """\
openjdk version "21.0.8" 2025-07-15
OpenJDK Runtime Environment JBR-21.0.8+9-1038.68-jcef (build 21.0.8+9-b1038.68)
OpenJDK 64-Bit Server VM JBR-21.0.8+9-1038.68-jcef (build 21.0.8+9-b1038.68, mixed mode, sharing)
"""
# Not recorded: written after the banner of Eclipse Temurin.
JAVA_21_TEMURIN = """\
openjdk version "21.0.2" 2024-01-16 LTS
OpenJDK Runtime Environment Temurin-21.0.2+13 (build 21.0.2+13-LTS)
OpenJDK 64-Bit Server VM Temurin-21.0.2+13 (build 21.0.2+13-LTS, mixed mode, sharing)
"""
RETRACE_LAUNCHER = (
    "Retrace 9.6.0-alpha15 (build e651c0d3cd10cc3602da27678f5a3d9c77e5e03f from go/r8bot "
    "(luci-r8-custom-ci-jammy-c3d-us-central1-a-7-7kje))\n"
)
RETRACE_D8 = (
    "Retrace 9.0.3-dev (build 750a21b4f4281b1f453b649e0b84f1ba9c04f4fc from go/r8bot "
    "(luci-r8-custom-ci-jammy-10-f6w9))\n"
)
# What the launcher prints on stdout when it cannot start (spike S-10).
LAUNCHER_ERRORS = [
    "\nERROR: JAVA_HOME is set to an invalid directory: /nonexistent\n\n"
    "Please set the JAVA_HOME variable in your environment to match the\n"
    "location of your Java installation.\n",
    "This tool requires JDK 17 or later. Your version was detected as 11.0.29.\n"
    "To override this check, set SKIP_JDK_VERSION_CHECK.\n",
    "\nERROR: JAVA_HOME is not set and no 'java' command could be found in your PATH.\n",
]


def test_reads_the_versions_of_adb_and_of_platform_tools() -> None:
    assert parse_adb_version(ADB) == "1.0.41 (37.0.3)"
    assert parse_adb_version("Android Debug Bridge version 1.0.39\n") == "1.0.39"


def test_reads_the_version_of_aapt2() -> None:
    assert parse_aapt2_version(AAPT2) == "2.20-14042983"


@pytest.mark.parametrize(
    ("output", "version", "major"),
    [
        (JAVA_8_UBUNTU, "1.8.0_514", 8),
        (JAVA_11_ZULU, "11.0.29", 11),
        (JAVA_17_UBUNTU, "17.0.21.1", 17),
        (JAVA_21_JBR, "21.0.8", 21),
        (JAVA_21_TEMURIN, "21.0.2", 21),
        ('openjdk version "25" 2025-09-16\n', "25", 25),
        ("Picked up JAVA_TOOL_OPTIONS: -Xmx1g\n" + JAVA_21_JBR, "21.0.8", 21),
    ],
)
def test_reads_the_version_of_java(output: str, version: str, major: int) -> None:
    assert parse_java_version(output) == (version, major)


@given(st.integers(2, 99), st.integers(0, 99))
def test_the_major_of_java_is_its_first_number_after_java_8(major: int, minor: int) -> None:
    assert parse_java_version(f'openjdk version "{major}.{minor}.1"') == (
        f"{major}.{minor}.1",
        major,
    )


@given(st.integers(0, 8), st.integers(0, 999))
def test_the_major_of_an_old_java_is_its_second_number(major: int, update: int) -> None:
    version = f"1.{major}.0_{update}"

    assert parse_java_version(f'java version "{version}"') == (version, major)


@pytest.mark.parametrize(
    ("output", "version"), [(RETRACE_LAUNCHER, "9.6.0-alpha15"), (RETRACE_D8, "9.0.3-dev")]
)
def test_reads_the_version_of_retrace(output: str, version: str) -> None:
    assert parse_retrace_version(output) == version


@pytest.mark.parametrize("output", ["", *LAUNCHER_ERRORS])
def test_finds_no_version_where_there_is_none(output: str) -> None:
    for parse in (
        parse_adb_version,
        parse_aapt2_version,
        parse_java_version,
        parse_retrace_version,
    ):
        assert parse(output) is None


def test_compares_version_folders_as_numbers_and_skips_other_names() -> None:
    names = ["9.0.0", "latest", "36.0.0", "36.1.0", "36.1.0-rc1", "debian", "36.0", "35.0.0-rc4"]

    assert newest_first(names) == [
        "36.1.0",
        "36.1.0-rc1",
        "36.0.0",
        "36.0",
        "35.0.0-rc4",
        "9.0.0",
    ]


@given(st.lists(st.tuples(st.integers(0, 999), st.integers(0, 999), st.integers(0, 999))))
def test_orders_any_versions_from_the_highest(numbers: list[tuple[int, int, int]]) -> None:
    names = [".".join(map(str, version)) for version in numbers]

    ordered = newest_first(names)

    assert [tuple(map(int, name.split("."))) for name in ordered] == sorted(numbers, reverse=True)


@given(st.lists(st.text()))
def test_orders_only_names_that_it_was_given(names: list[str]) -> None:
    assert set(newest_first(names)) <= set(names)
