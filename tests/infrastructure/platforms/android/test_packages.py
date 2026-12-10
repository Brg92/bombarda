# SPDX-License-Identifier: Apache-2.0
"""The readings of `pm list packages` and of the cut package dump (ADR-0037)."""

import logging

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import PortError
from bombarda.domain.identity import PackageName
from bombarda.infrastructure.platforms.android.packages import (
    parse_package_list,
    parse_package_versions,
)

APP = PackageName("com.example.app")
OTHER = PackageName("org.example.other")

DUMP = """\
  Package [com.example.app] (1a2b3c):
    versionCode=42 minSdk=26 targetSdk=36
    versionName=1.4.2
  Package [org.example.other] (4d5e6f):
    versionCode=7 minSdk=21 targetSdk=34
    versionName=2.0 beta
Hidden system packages:
  Package [com.example.app] (7a8b9c):
    versionCode=1 minSdk=26 targetSdk=36
    versionName=1.0
"""


def entry(name: str, *lines: str) -> str:
    return "\n".join([f"  Package [{name}] (1a2b3c):", *lines]) + "\n"


def test_an_empty_list_is_a_device_without_apps() -> None:
    assert parse_package_list("") == []


@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_reads_one_package_per_line_and_ignores_blank_lines(end: str) -> None:
    output = end.join(["package:org.example.other", "", "package:com.example.app", "  ", ""])

    assert parse_package_list(output) == [OTHER, APP]


def test_lists_a_repeated_package_once() -> None:
    assert parse_package_list("package:com.example.app\npackage:com.example.app\n") == [APP]


@pytest.mark.parametrize(
    "line",
    [
        "Error: java.lang.IllegalArgumentException: Bad user number: current",
        "Exception occurred while executing 'list':",
        "cmd: Can't find service: package",
    ],
)
def test_an_error_of_the_device_is_raised_with_its_line(line: str) -> None:
    with pytest.raises(PortError) as raised:
        parse_package_list(f"package:com.example.app\n{line}\n")

    assert line in str(raised.value)


@pytest.mark.parametrize("name", ["", "android", "com.example.app extra"])
def test_a_line_without_a_package_name_is_an_error(name: str) -> None:
    with pytest.raises(PortError, match="could not be listed"):
        parse_package_list(f"package:{name}\n")


@pytest.mark.parametrize("end", ["\n", "\r\n"])
def test_reads_the_versions_and_ignores_the_factory_ones(end: str) -> None:
    assert parse_package_versions(DUMP.replace("\n", end)) == {
        APP: ("1.4.2", 42),
        OTHER: ("2.0 beta", 7),
    }


def test_keeps_the_first_entry_of_a_package() -> None:
    output = entry(APP.value, "    versionName=2.0") + entry(APP.value, "    versionName=1.0")

    assert parse_package_versions(output) == {APP: ("2.0", None)}


@pytest.mark.parametrize(
    "lines",
    [(), ("    versionName=",), ("    versionName=null",)],
    ids=["absent", "empty", "null"],
)
def test_a_version_name_the_device_does_not_have_is_unknown(lines: tuple[str, ...]) -> None:
    output = entry(APP.value, "    versionCode=3 minSdk=26 targetSdk=36", *lines)

    assert parse_package_versions(output) == {APP: (None, 3)}


@pytest.mark.parametrize("code", ["", "-1", "seven", "²", "9" * 5000])
def test_a_version_code_that_is_not_a_number_is_unknown_and_logged(
    code: str, caplog: pytest.LogCaptureFixture
) -> None:
    output = entry(APP.value, f"    versionCode={code} minSdk=26", "    versionName=1.0") + entry(
        OTHER.value, "    versionCode=7"
    )

    with caplog.at_level(logging.WARNING):
        versions = parse_package_versions(output)

    assert versions == {APP: ("1.0", None), OTHER: (None, 7)}
    assert APP.value in caplog.text


def test_gives_the_lines_of_an_unnamed_entry_to_no_other_package() -> None:
    output = entry(APP.value) + entry("android", "    versionCode=36", "    versionName=16")

    assert parse_package_versions(output) == {APP: (None, None)}


def test_does_not_split_a_version_name_at_a_unicode_separator() -> None:
    output = entry(APP.value, "    versionName=1\u2028    versionCode=9")

    assert parse_package_versions(output) == {APP: ("1\u2028    versionCode=9", None)}


def test_ignores_the_lines_it_does_not_know() -> None:
    output = "Packages:\n    versionCode=5\n" + entry(APP.value, "    firstInstallTime=today")

    assert parse_package_versions(output) == {APP: (None, None)}


_SEGMENT = st.from_regex(r"[A-Za-z][A-Za-z0-9_]{0,8}", fullmatch=True)
_PACKAGES = st.builds(PackageName, st.lists(_SEGMENT, min_size=2, max_size=4).map(".".join))
_DUMP_LINES = st.sampled_from(
    [
        "  Package [com.example.app] (1a2b3c):",
        "  Package [android] (1a2b3c):",
        "  Package [",
        "    versionCode=",
        "    versionCode=12 minSdk=1",
        "    versionName=",
        "Hidden system packages:",
    ]
)


@given(st.lists(_PACKAGES))
def test_any_list_of_packages_is_read_back(packages: list[PackageName]) -> None:
    output = "".join(f"package:{package.value}\n" for package in packages)

    assert set(parse_package_list(output)) == set(packages)


@given(st.lists(_DUMP_LINES | st.text()).map("\n".join))
def test_no_text_makes_the_reading_of_the_dump_fail(output: str) -> None:
    for _, code in parse_package_versions(output).values():
        assert code is None or code >= 0
