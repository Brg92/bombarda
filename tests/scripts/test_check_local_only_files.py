# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/check_local_only_files.py, the tracked local-only files check.

The patterns used here are made up on purpose: the real ones live in a repository variable.
"""

import subprocess
from pathlib import Path

import pytest

from scripts import check_local_only_files
from scripts.check_local_only_files import find_tracked, matches, parse_patterns


def test_parse_patterns_drops_blanks_comments_and_padding() -> None:
    raw = "\n  .toolcache/  \n\n# a comment\nNOTES.local.md\r\n   \n"
    assert parse_patterns(raw) == [".toolcache/", "NOTES.local.md"]


@pytest.mark.parametrize("raw", ["", "\n\n", "# only a comment\n", "   "])
def test_parse_patterns_of_nothing(raw: str) -> None:
    assert parse_patterns(raw) == []


@pytest.mark.parametrize(
    ("pattern", "path", "expected"),
    [
        # A pattern without a slash matches a name at any depth, file or directory.
        ("NOTES.local.md", "NOTES.local.md", True),
        ("NOTES.local.md", "docs/NOTES.local.md", True),
        ("NOTES.local.md", "docs/NOTES.local.md.bak", False),
        (".toolcache", ".toolcache/settings.json", True),
        (".toolcache", "src/.toolcache/settings.json", True),
        (".toolcache", "src/toolcache/settings.json", False),
        ("*.local.md", "docs/a.local.md", True),
        ("*.local.md", "docs/a.md", False),
        # A trailing slash does not change the meaning.
        (".toolcache/", ".toolcache/settings.json", True),
        (".toolcache/", "src/.toolcache/settings.json", True),
        # A pattern with a slash is matched from the root and covers what is below.
        ("config/local", "config/local/a.toml", True),
        ("config/local", "config/local", True),
        ("config/local", "other/config/local/a.toml", False),
        ("config/local/", "config/local/a.toml", True),
        ("/config/local", "config/local/a.toml", True),
        ("/NOTES.local.md", "NOTES.local.md", True),
        ("config/*.toml", "config/a.toml", True),
        ("config/*.toml", "config/sub/a.toml", True),
        ("config/*.toml", "src/config/a.toml", False),
        ("docs/*/private", "docs/x/private/a.md", True),
        # Degenerate patterns match nothing.
        ("/", "a.py", False),
        ("", "a.py", False),
    ],
)
def test_matches(pattern: str, path: str, expected: bool) -> None:
    assert matches(pattern, path) is expected


def test_find_tracked_keeps_order_and_ignores_unrelated_paths() -> None:
    paths = ["README.md", ".toolcache/a", "src/x.py", "NOTES.local.md"]
    assert find_tracked([".toolcache/", "NOTES.local.md"], paths) == [
        ".toolcache/a",
        "NOTES.local.md",
    ]
    assert find_tracked([], paths) == []


def _git(directory: Path, *arguments: str) -> None:
    subprocess.run(["git", "-C", str(directory), *arguments], check=True, capture_output=True)


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    _git(tmp_path, "init", "-q")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "a.py").write_text("x = 1\n", encoding="utf-8")
    (tmp_path / ".toolcache").mkdir()
    (tmp_path / ".toolcache" / "settings.json").write_text("{}\n", encoding="utf-8")
    (tmp_path / "with space.txt").write_text("x\n", encoding="utf-8")
    _git(tmp_path, "add", "src/a.py", "with space.txt")
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_tracked_files_lists_only_tracked_paths(repository: Path) -> None:
    assert sorted(check_local_only_files.tracked_files()) == ["src/a.py", "with space.txt"]
    _git(repository, "add", ".toolcache/settings.json")
    assert ".toolcache/settings.json" in check_local_only_files.tracked_files()


@pytest.mark.parametrize(
    ("variable", "path"), [("GIT_DIR", ".git"), ("GIT_INDEX_FILE", ".git/index")]
)
def test_tracked_files_ignores_inherited_git_variables(
    variable: str,
    path: str,
    repository: Path,
    tmp_path_factory: pytest.TempPathFactory,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    del repository
    decoy = tmp_path_factory.mktemp("decoy")
    _git(decoy, "init", "-q")
    (decoy / "decoy.txt").write_text("x\n", encoding="utf-8")
    _git(decoy, "add", "decoy.txt")
    monkeypatch.setenv(variable, str(decoy / path))

    assert sorted(check_local_only_files.tracked_files()) == ["src/a.py", "with space.txt"]


def test_main_passes_when_the_forbidden_files_are_not_tracked(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    del repository
    assert check_local_only_files.main({"LOCAL_ONLY_PATHS": ".toolcache/\nNOTES.local.md"}) == 0
    assert "No tracked file matches the 2 local-only pattern(s)" in capsys.readouterr().out


def test_main_fails_when_a_forbidden_file_is_tracked(
    repository: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _git(repository, "add", ".toolcache/settings.json")
    assert check_local_only_files.main({"LOCAL_ONLY_PATHS": ".toolcache/"}) == 1
    error = capsys.readouterr().err
    assert "tracked local-only file: .toolcache/settings.json" in error
    assert "1 local-only file(s) are tracked" in error


@pytest.mark.parametrize("value", [None, "", "\n\n", "# nothing\n"])
def test_main_skips_with_a_warning_when_the_variable_is_empty(
    value: str | None, capsys: pytest.CaptureFixture[str]
) -> None:
    environ = {} if value is None else {"LOCAL_ONLY_PATHS": value}
    assert check_local_only_files.main(environ) == 0
    assert capsys.readouterr().out.startswith("::warning")


def test_main_reads_the_process_environment(
    repository: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _git(repository, "add", ".toolcache/settings.json")
    monkeypatch.setenv("LOCAL_ONLY_PATHS", ".toolcache")
    assert check_local_only_files.main() == 1
