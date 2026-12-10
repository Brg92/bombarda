# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/check_licenses.py, the dependency license check."""

import pytest

from scripts import check_licenses
from scripts.check_licenses import (
    ALLOWED,
    REVIEWED,
    RUNTIME_REVIEWED,
    ExpressionError,
    Package,
    ProjectNotInstalledError,
    check_package,
    check_packages,
    check_runtime_dependencies,
    evaluate_expression,
    installed_requirements,
    normalize_name,
    runtime_chains,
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
        Package("a", expression="MIT-CMU"),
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


def test_runtime_chains_follows_requirements_transitively() -> None:
    graph = {
        "bombarda": ["Direct_Dep>=1.0"],
        "direct-dep": ["middle"],
        "middle": ["deep (>=2)"],
        "deep": [],
        "unrelated": [],
    }
    assert runtime_chains(graph.get) == {
        "direct-dep": ("bombarda", "direct-dep"),
        "middle": ("bombarda", "direct-dep", "middle"),
        "deep": ("bombarda", "direct-dep", "middle", "deep"),
    }


def test_runtime_chains_reports_a_shortest_chain() -> None:
    graph = {"bombarda": ["a", "b"], "a": ["c"], "c": ["target"], "b": ["target"], "target": []}
    assert runtime_chains(graph.get)["target"] == ("bombarda", "b", "target")


@pytest.mark.parametrize(
    ("requirement", "followed"),
    [
        ('dep; python_version >= "3"', True),
        ('dep; python_version < "3"', False),
        ('dep; sys_platform == "no-such-platform"', False),
        ('dep; extra == "cli"', False),
        ('dep; extra == "cli" or python_version >= "3"', True),
    ],
)
def test_runtime_chains_evaluates_markers(requirement: str, followed: bool) -> None:
    graph = {"bombarda": [requirement], "dep": []}
    assert ("dep" in runtime_chains(graph.get)) is followed


@pytest.mark.parametrize(
    ("requirement", "followed"),
    [
        ("library", False),
        ("library[other]", False),
        ("library[fast-io]", True),
        ("library[Fast_IO]", True),
    ],
)
def test_runtime_chains_follows_only_requested_extras(requirement: str, followed: bool) -> None:
    graph = {"bombarda": [requirement], "library": ['dep; extra == "fast-io"'], "dep": []}
    assert ("dep" in runtime_chains(graph.get)) is followed


def test_runtime_chains_reads_a_package_again_for_a_new_extra() -> None:
    graph = {
        "bombarda": ["library", "wrapper"],
        "wrapper": ["library[cli]"],
        "library": ['dep; extra == "cli"'],
        "dep": [],
    }
    assert runtime_chains(graph.get)["dep"] == ("bombarda", "wrapper", "library", "dep")


def test_runtime_chains_ends_on_a_cycle() -> None:
    graph = {"bombarda": ["a"], "a": ["b[x]"], "b": ["a[y]", "bombarda"]}
    assert sorted(runtime_chains(graph.get)) == ["a", "b"]


def test_runtime_chains_skips_requirements_that_are_not_installed() -> None:
    graph = {"bombarda": ["absent", "present"], "present": []}
    assert list(runtime_chains(graph.get)) == ["present"]


def test_runtime_chains_needs_the_project_to_be_installed() -> None:
    with pytest.raises(ProjectNotInstalledError, match="bombarda is not installed"):
        runtime_chains(lambda _: None)


def test_installed_requirements_reads_this_environment() -> None:
    requirements = installed_requirements("pytest")
    assert requirements is not None
    assert any(line.startswith("pluggy") for line in requirements)
    assert installed_requirements("no-such-distribution") is None


@pytest.mark.parametrize(
    ("graph", "chain"),
    [
        ({"bombarda": ["hypothesis"], "hypothesis": []}, "bombarda -> hypothesis"),
        (
            {
                "bombarda": ["first"],
                "first": ["second"],
                "second": ["Hypothesis"],
                "hypothesis": [],
            },
            "bombarda -> first -> second -> hypothesis",
        ),
    ],
)
def test_a_reviewed_runtime_dependency_is_rejected(graph: dict[str, list[str]], chain: str) -> None:
    [(name, reason)] = check_runtime_dependencies(runtime_chains(graph.get))
    assert name == "hypothesis"
    assert "mpl-2.0" in reason
    assert chain in reason
    assert "ADR-0027" in reason


@pytest.mark.parametrize(
    "requirements",
    [
        [],
        ['hypothesis; extra == "testing"'],
        ['hypothesis; python_version < "3"'],
    ],
)
def test_a_reviewed_package_outside_the_runtime_tree_is_accepted(requirements: list[str]) -> None:
    graph = {"bombarda": requirements, "hypothesis": []}
    assert check_runtime_dependencies(runtime_chains(graph.get)) == []


@pytest.mark.parametrize("arguments", [[], ["--ignore", "hypothesis"], ["--ignore", "middle"]])
def test_main_fails_on_a_reviewed_runtime_dependency(
    arguments: list[str], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    graph = {"bombarda": ["middle"], "middle": ["hypothesis"], "hypothesis": []}
    monkeypatch.setattr(check_licenses, "installed_requirements", graph.get)
    monkeypatch.setattr(
        check_licenses,
        "installed_packages",
        lambda: [
            Package("hypothesis", expression="MPL-2.0"),
            Package("middle", expression="MIT"),
        ],
    )
    assert check_licenses.main(["prog", *arguments]) == 1
    output = capsys.readouterr()
    assert "hypothesis: reviewed license mpl-2.0" in output.err
    assert "bombarda -> middle -> hypothesis" in output.err
    assert "Reviewed packages in the runtime dependency tree: 1" in output.err
    assert "dependencies rejected" not in output.err
    assert output.out == ""


def test_main_accepts_a_reviewed_development_dependency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    graph: dict[str, list[str]] = {"bombarda": [], "hypothesis": []}
    monkeypatch.setattr(check_licenses, "installed_requirements", graph.get)
    monkeypatch.setattr(
        check_licenses,
        "installed_packages",
        lambda: [Package("hypothesis", expression="MPL-2.0")],
    )
    assert check_licenses.main(["prog"]) == 0


def test_main_fails_when_the_project_is_not_installed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    graph: dict[str, list[str]] = {}
    monkeypatch.setattr(check_licenses, "installed_requirements", graph.get)
    assert check_licenses.main(["prog"]) == 1
    assert "bombarda is not installed" in capsys.readouterr().err


# certifi declares its license with a classifier (and the legacy field), not an expression.
CERTIFI = Package(
    "certifi",
    classifiers=["License :: OSI Approved :: Mozilla Public License 2.0 (MPL 2.0)"],
    legacy="MPL-2.0",
)


@pytest.mark.parametrize("package", [CERTIFI, Package("Certifi", expression="MPL-2.0")])
def test_a_runtime_reviewed_package_is_accepted_with_its_reviewed_license(
    package: Package,
) -> None:
    assert check_package(package) is None


@pytest.mark.parametrize(
    "package",
    [
        Package("certifi", expression="GPL-3.0-only"),
        Package("certifi", expression="MPL-2.0 AND GPL-3.0-only"),
        Package(
            "certifi",
            classifiers=["License :: OSI Approved :: GNU General Public License v3 (GPLv3)"],
        ),
        Package("other-package", classifiers=CERTIFI.classifiers),
    ],
)
def test_a_runtime_review_covers_one_package_and_one_license(package: Package) -> None:
    assert check_package(package) is not None


@pytest.mark.parametrize(
    "graph",
    [
        {"bombarda": ["certifi"], "certifi": []},
        {
            "bombarda": ["adbutils"],
            "adbutils": ["requests"],
            "requests": ["certifi"],
            "certifi": [],
        },
    ],
)
def test_main_accepts_a_runtime_reviewed_package_in_the_runtime_tree(
    graph: dict[str, list[str]], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(check_licenses, "installed_requirements", graph.get)
    monkeypatch.setattr(check_licenses, "installed_packages", lambda: [CERTIFI])
    assert "certifi" in runtime_chains(graph.get)
    assert check_licenses.main(["prog"]) == 0


def test_no_package_is_reviewed_both_for_development_and_for_runtime() -> None:
    assert not REVIEWED.keys() & RUNTIME_REVIEWED.keys()
