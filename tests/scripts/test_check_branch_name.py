# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/check_branch_name.py, the branch name attribution check."""

import pytest

from scripts import check_branch_name
from scripts.check_branch_name import find_violations


@pytest.mark.parametrize(
    "branch",
    [
        "ci/m1-2-github-actions",
        "feat/intent-fuzzer",
        "fix/logcat-pid-filter",
        "docs/adr-0002-config-format",
        "feat/report-generation",
        "feat/regenerated-with-fixes",
        "feat/generated-without-network",
        "feat/co-author-support",
        "feat/authored-by-header",
        "dependabot/uv/python-1234abcd",
    ],
)
def test_clean_branch_names(branch: str) -> None:
    assert find_violations(branch) == []


@pytest.mark.parametrize(
    "branch",
    [
        "feat/co-authored-by-someone",
        "feat/CO-AUTHORED-BY-someone",
        "feat/co_authored_by_someone",
        "feat/coauthoredby",
        "co-authored-by/feature",
    ],
)
def test_co_author_in_branch_name(branch: str) -> None:
    assert find_violations(branch) == ["co-author trailer"]


@pytest.mark.parametrize(
    "branch",
    [
        "feat/generated-with-a-tool",
        "feat/generated-by-a-tool",
        "feat/Generated_With_a_tool",
        "feat/generated.by.tool",
        "generated-with/feature",
        "feat/x-generated-by",
    ],
)
def test_generated_footer_in_branch_name(branch: str) -> None:
    assert find_violations(branch) == ['"generated with/by" footer']


def test_both_kinds_are_reported() -> None:
    assert find_violations("feat/co-authored-by-generated-with") == [
        "co-author trailer",
        '"generated with/by" footer',
    ]


def test_main_accepts_a_clean_branch(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_branch_name.main({"BRANCH_NAME": "ci/m1-2-github-actions"}) == 0
    assert "clean" in capsys.readouterr().out


def test_main_rejects_an_attributed_branch(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_branch_name.main({"BRANCH_NAME": "feat/generated-by-a-tool"}) == 1
    error = capsys.readouterr().err
    assert "branch name:" in error
    assert "Rename the branch" in error


def test_main_requires_the_variable(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_branch_name.main({}) == 2
    assert "BRANCH_NAME is not set" in capsys.readouterr().err


def test_main_reads_the_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BRANCH_NAME", "docs/explain-the-checks")
    assert check_branch_name.main() == 0
