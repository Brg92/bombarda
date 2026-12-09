# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/check_pr_title.py, the pull request title check."""

import pytest

from scripts import check_pr_title
from scripts.check_pr_title import DEPENDABOT_LOGIN, MAX_LENGTH, TYPES, find_problems


@pytest.mark.parametrize(
    "title",
    [
        "feat: add the event bus",
        "feat(domain): add the coordinates value object",
        "fix(sentinel)!: keep the pid filter across restarts",
        "feat!: drop the legacy flag",
        "docs(adr): add ADR-0017 on the ci pipeline",
        "ci(deps): bump the actions group with 3 updates",
        "build(deps): bump hypothesis from 6.170.35 to 6.171.100",
        "chore: configure ruff and pytest",
        "refactor(application/bus): split the dispatcher",
        "test(domain.events): cover the ordering rules",
        "ci: add the github actions pipeline",
        "perf: 2x faster tree pruning",
        "style: " + "a" * (MAX_LENGTH - len("style: ")),
    ],
)
def test_valid_titles(title: str) -> None:
    assert find_problems(title) == []


@pytest.mark.parametrize("type_", TYPES)
def test_every_documented_type_is_accepted(type_: str) -> None:
    assert find_problems(f"{type_}: do a thing") == []


@pytest.mark.parametrize(
    "title",
    [
        "",
        "add the event bus",
        "feat add the event bus",
        "feat:add the event bus",
        "feat : add the event bus",
        "feat(): add the event bus",
        "feat(Domain): add the event bus",
        "feat(domain) add the event bus",
        "Feat: add the event bus",
        "feat:",
        "feat:  add the event bus",
        "Merge pull request #12 from owner/branch",
        'Revert "feat: add the event bus"',
    ],
)
def test_malformed_titles(title: str) -> None:
    assert find_problems(title) == [
        "the title must look like `<type>(<optional scope>): <description>`"
    ]


def test_unknown_type_is_reported() -> None:
    [problem] = find_problems("feature: add the event bus")
    assert "unknown type 'feature'" in problem


def test_description_must_start_in_lowercase() -> None:
    assert find_problems("feat: Add the event bus") == [
        "the description must start with a lowercase letter"
    ]


def test_description_must_not_end_with_a_period() -> None:
    assert find_problems("feat: add the event bus.") == [
        "the description must not end with a period"
    ]


def test_length_limit_is_72_characters() -> None:
    at_limit = "feat: " + "a" * (MAX_LENGTH - len("feat: "))
    assert len(at_limit) == MAX_LENGTH
    assert find_problems(at_limit) == []
    assert find_problems(at_limit + "a") == [
        f"the title has {MAX_LENGTH + 1} characters; the maximum is {MAX_LENGTH}"
    ]


def test_several_problems_are_all_reported() -> None:
    problems = find_problems("wip: Add the event bus.")
    assert len(problems) == 3


@pytest.mark.parametrize(
    "title",
    [
        "feat: add a thing\nco-authored-by: x",
        "feat: add a thing\r\n",
        " feat: add a thing",
        "feat: ",
    ],
)
def test_multiline_or_padded_titles_are_rejected(title: str) -> None:
    assert len(find_problems(title)) == 1


def test_main_accepts_a_valid_title(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_pr_title.main({"PR_TITLE": "ci: add the github actions pipeline"}) == 0
    assert "valid (35 characters)" in capsys.readouterr().out


def test_main_rejects_an_invalid_title(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_pr_title.main({"PR_TITLE": "Add things"}) == 1
    error = capsys.readouterr().err
    assert "pull request title: the title must look like" in error
    assert "CONTRIBUTING.md" in error


def test_main_requires_the_variable(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_pr_title.main({}) == 2
    assert "PR_TITLE is not set" in capsys.readouterr().err


def test_main_reads_the_process_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PR_TITLE", "docs: explain the checks")
    assert check_pr_title.main() == 0


LONG_DEPENDABOT_TITLE = (
    "build(deps): update uv-build requirement from <0.12,>=0.11.0 to >=0.11.0,<0.14"
    " in the python group"
)


def test_the_length_limit_applies_to_every_author_but_dependabot() -> None:
    assert len(LONG_DEPENDABOT_TITLE) > MAX_LENGTH
    too_long = [f"the title has {len(LONG_DEPENDABOT_TITLE)} characters; the maximum is 72"]
    assert find_problems(LONG_DEPENDABOT_TITLE) == too_long
    assert find_problems(LONG_DEPENDABOT_TITLE, "Brg92") == too_long
    assert find_problems(LONG_DEPENDABOT_TITLE, DEPENDABOT_LOGIN) == []


@pytest.mark.parametrize(
    "author", ["dependabot", "Dependabot[bot]", "dependabot[bot] ", "app/dependabot"]
)
def test_only_the_exact_dependabot_login_is_exempt(author: str) -> None:
    assert len(find_problems(LONG_DEPENDABOT_TITLE, author)) == 1


@pytest.mark.parametrize(
    ("title", "reason"),
    [
        ("deps(deps): bump the python group with 2 updates", "unknown type"),
        ("build(deps): Bump the python group with 2 updates", "lowercase"),
        ("build(deps): bump the python group with 2 updates.", "period"),
        ("bump the python group with 2 updates", "must look like"),
    ],
)
def test_dependabot_still_follows_every_other_rule(title: str, reason: str) -> None:
    [problem] = find_problems(title, DEPENDABOT_LOGIN)
    assert reason in problem


def test_main_accepts_a_long_dependabot_title(capsys: pytest.CaptureFixture[str]) -> None:
    environ = {"PR_TITLE": LONG_DEPENDABOT_TITLE, "PR_AUTHOR": DEPENDABOT_LOGIN}
    assert check_pr_title.main(environ) == 0
    assert "valid" in capsys.readouterr().out


def test_main_rejects_the_same_title_from_anyone_else(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_pr_title.main({"PR_TITLE": LONG_DEPENDABOT_TITLE, "PR_AUTHOR": "Brg92"}) == 1
    assert check_pr_title.main({"PR_TITLE": LONG_DEPENDABOT_TITLE}) == 1
    assert "the maximum is 72" in capsys.readouterr().err
