# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/check_licenses.py, the dependency license check."""

import pytest

from scripts import check_licenses
from scripts.check_licenses import (
    ALLOWED,
    ExpressionError,
    Package,
    check_package,
    check_packages,
    evaluate_expression,
    normalize_name,
)


@pytest.mark.parametrize(
    ("expression", "expected"),
    [
        ("MIT", True),
        ("mit", True),
        ("Apache-2.0", True),
        ("BSD-3-Clause", True),
        ("MPL-2.0", False),
        ("GPL-3.0-only", False),
        ("GPL-2.0-only", False),
        ("Apache-2.0 OR BSD-2-Clause", True),
        ("MPL-2.0 OR MIT", True),
        ("MPL-2.0 OR GPL-3.0-only", False),
        ("MIT AND BSD-3-Clause", True),
        ("MIT AND MPL-2.0", False),
        ("MPL-2.0 AND MIT", False),
        ("(MIT OR GPL-3.0-only) AND Apache-2.0", True),
        ("(MPL-2.0 OR GPL-3.0-only) AND Apache-2.0", False),
        ("MIT or Apache-2.0", True),
        ("MIT AND GPL-3.0-only OR Apache-2.0", True),
        ("MIT AND (GPL-3.0-only OR MPL-2.0)", False),
        ("Apache-2.0+", True),
    ],
)
def test_evaluate_expression(expression: str, expected: bool) -> None:
    assert evaluate_expression(expression, ALLOWED) is expected


@pytest.mark.parametrize(
    "expression",
    ["", "MIT AND", "OR MIT", "(MIT", "MIT)", "MIT MIT", "GPL-2.0-only WITH Classpath-exception"],
)
def test_evaluate_expression_rejects_unsupported_syntax(expression: str) -> None:
    with pytest.raises(ExpressionError):
        evaluate_expression(expression, ALLOWED)


def test_normalize_name_follows_pep_503() -> None:
    assert normalize_name("Typing_Extensions") == "typing-extensions"
    assert normalize_name("zope.interface") == "zope-interface"
    assert normalize_name("a--b__c") == "a-b-c"


@pytest.mark.parametrize(
    "package",
    [
        Package("a", expression="MIT"),
        Package("a", expression="Apache-2.0 OR BSD-2-Clause"),
        Package("a", expression="0BSD"),
        Package("a", classifiers=["License :: OSI Approved :: MIT License"]),
        Package("a", classifiers=["License :: OSI Approved :: BSD License"]),
        Package("a", classifiers=["License :: OSI Approved :: Apache Software License"]),
        Package("a", classifiers=["License :: OSI Approved :: Python Software Foundation License"]),
        Package(
            "a",
            classifiers=[
                "Programming Language :: Python",
                "License :: OSI Approved :: MIT License",
            ],
        ),
        Package("a", legacy="MIT"),
        Package("a", legacy="Apache 2.0"),
        Package("a", legacy="BSD"),
        Package("a", expression="MIT", classifiers=["License :: Other/Proprietary License"]),
        Package("a", classifiers=["License :: OSI Approved :: MIT License"], legacy="Custom"),
    ],
)
def test_allowed_packages_are_accepted(package: Package) -> None:
    assert check_package(package) is None


@pytest.mark.parametrize(
    ("package", "reason"),
    [
        (Package("a", expression="GPL-3.0-only"), "license expression not allowed"),
        (Package("a", expression="MPL-2.0"), "license expression not allowed"),
        (Package("a", expression="MIT WITH Exception"), "cannot evaluate"),
        (
            Package(
                "a",
                classifiers=["License :: OSI Approved :: GNU General Public License v3 (GPLv3)"],
            ),
            "unrecognized license",
        ),
        (Package("a", legacy="GPLv3"), "unrecognized license"),
        (Package("a", legacy="MIT License\nPermission is hereby granted"), "no usable license"),
        (Package("a", legacy="x" * 101), "no usable license"),
        (Package("a"), "no usable license"),
        (Package("a", expression="  ", legacy=None), "no usable license"),
        (
            Package(
                "a",
                classifiers=[
                    "License :: OSI Approved :: MIT License",
                    "License :: OSI Approved :: GNU General Public License v3 (GPLv3)",
                ],
            ),
            "unrecognized license",
        ),
    ],
)
def test_other_packages_are_rejected(package: Package, reason: str) -> None:
    result = check_package(package)
    assert result is not None
    assert reason in result


def test_a_reviewed_package_is_accepted_only_with_its_reviewed_license() -> None:
    assert check_package(Package("Hypothesis", expression="MPL-2.0")) is None
    assert check_package(Package("hypothesis", expression="GPL-3.0-only")) is not None
    assert check_package(Package("other-package", expression="MPL-2.0")) is not None


def test_check_packages_sorts_problems_and_skips_ignored_names() -> None:
    packages = [
        Package("zeta", expression="GPL-3.0-only"),
        Package("Bombarda", expression="GPL-3.0-only"),
        Package("alpha", expression="GPL-3.0-only"),
        Package("fine", expression="MIT"),
    ]
    problems = check_packages(packages, ignore=["bombarda"])
    assert [name for name, _ in problems] == ["alpha", "zeta"]


def test_main_passes_on_the_installed_environment(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_licenses.main(["prog"]) == 0
    assert "all licenses are allowed" in capsys.readouterr().out


def test_main_fails_when_a_dependency_is_rejected(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(
        check_licenses,
        "installed_packages",
        lambda: [
            Package("bombarda", expression="Apache-2.0"),
            Package("bad", expression="GPL-3.0-only"),
        ],
    )
    assert check_licenses.main(["prog"]) == 1
    error = capsys.readouterr().err
    assert "bad: license expression not allowed: GPL-3.0-only" in error
    assert "1 of 1 dependencies rejected" in error


def test_main_honors_ignore(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        check_licenses, "installed_packages", lambda: [Package("bad", expression="GPL-3.0-only")]
    )
    assert check_licenses.main(["prog", "--ignore", "bad"]) == 0


@pytest.mark.parametrize("arguments", [["--bogus"], ["--ignore"]])
def test_main_rejects_bad_arguments(
    arguments: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert check_licenses.main(["prog", *arguments]) == 2
    assert "usage: prog" in capsys.readouterr().err
