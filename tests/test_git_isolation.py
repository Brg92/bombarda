# SPDX-License-Identifier: Apache-2.0
"""Regression tests: the test suite must not touch the repository named by GIT_* variables.

A second pytest runs the tests that call git, with an environment like the one a git hook gets,
pointing at a decoy repository standing in for the real one.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _snapshot(git_dir: Path) -> dict[str, bytes]:
    """The content of every file of a git directory: config, HEAD, index, objects, refs."""
    return {
        str(path.relative_to(git_dir)): path.read_bytes()
        for path in git_dir.rglob("*")
        if path.is_file()
    }


def _git(directory: Path, *arguments: str) -> None:
    identity = ["-c", "user.name=test", "-c", "user.email=test@example.invalid"]
    subprocess.run(
        ["git", "-C", str(directory), *identity, *arguments], check=True, capture_output=True
    )


@pytest.fixture
def decoy(tmp_path: Path) -> Path:
    """A repository with a commit, so an index and a HEAD, and a linked worktree."""
    directory = tmp_path / "decoy"
    directory.mkdir()
    (directory / "kept.txt").write_text("kept\n", encoding="utf-8")
    _git(directory, "init", "-q")
    _git(directory, "add", "kept.txt")
    _git(directory, "commit", "-q", "--no-gpg-sign", "-m", "decoy")
    _git(directory, "worktree", "add", "-q", str(tmp_path / "linked"))
    return directory


@pytest.mark.parametrize(
    "variables",
    [
        pytest.param({"GIT_DIR": "decoy/.git"}, id="git-dir"),
        pytest.param({"GIT_DIR": "decoy/.git", "GIT_WORK_TREE": "decoy"}, id="work-tree"),
        # What `git rebase --exec` exports in a linked worktree: without isolation, `git init`
        # writes core.worktree into the configuration of the main repository.
        pytest.param(
            {"GIT_DIR": "decoy/.git/worktrees/linked", "GIT_WORK_TREE": "linked"},
            id="linked-worktree",
        ),
        # What a hook gets during a partial commit.
        pytest.param({"GIT_INDEX_FILE": "decoy/.git/index"}, id="index-file"),
    ],
)
def test_git_tests_leave_the_inherited_repository_untouched(
    variables: dict[str, str], decoy: Path, tmp_path: Path
) -> None:
    before = _snapshot(decoy / ".git")
    assert {"config", "HEAD", "index"} <= before.keys()
    basetemp = tmp_path / "run"
    inherited = {name: str(tmp_path / path) for name, path in variables.items()}

    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/scripts/test_check_local_only_files.py",
            "--no-cov",
            "-p",
            "no:cacheprovider",
            f"--basetemp={basetemp}",
        ],
        cwd=ROOT,
        env=os.environ | inherited,
        capture_output=True,
        text=True,
        check=False,
    )

    assert _snapshot(decoy / ".git") == before
    assert result.returncode == 0, result.stdout + result.stderr
    # The tests did their work in repositories of their own.
    assert list(basetemp.glob("*/.git/index"))
