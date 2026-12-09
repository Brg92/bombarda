# SPDX-License-Identifier: Apache-2.0
"""Tests for scripts/check_spdx_headers.py, the SPDX header check."""

from pathlib import Path

import pytest

from scripts import check_spdx_headers
from scripts.check_spdx_headers import HEADER, find_missing, has_header


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (f"{HEADER}\n", True),
        (f"{HEADER}\n\nimport os\n", True),
        (f"{HEADER}\r\nimport os\r\n", True),
        (f"#!/usr/bin/env python3\n{HEADER}\nimport os\n", True),
        ("", False),
        ("\n", False),
        ("import os\n", False),
        (f"import os\n{HEADER}\n", False),
        (f"\n{HEADER}\n", False),
        ("# SPDX-License-Identifier: MIT\n", False),
        ("# SPDX-License-Identifier: Apache-2.0 OR MIT\n", False),
        ("#!/usr/bin/env python3\nimport os\n", False),
        (f'"""Docstring first."""\n{HEADER}\n', False),
    ],
)
def test_has_header(tmp_path: Path, content: str, expected: bool) -> None:
    assert has_header(_write(tmp_path / "module.py", content)) is expected


def test_find_missing_walks_directories_recursively(tmp_path: Path) -> None:
    _write(tmp_path / "pkg" / "ok.py", f"{HEADER}\n")
    bad = _write(tmp_path / "pkg" / "sub" / "bad.py", "import os\n")
    stub = _write(tmp_path / "pkg" / "types.pyi", "x: int\n")
    assert find_missing([tmp_path]) == [bad, stub]


def test_find_missing_ignores_other_files_and_cache_directories(tmp_path: Path) -> None:
    _write(tmp_path / "notes.md", "no header here\n")
    _write(tmp_path / "data.json", "{}\n")
    _write(tmp_path / "__pycache__" / "cached.py", "import os\n")
    _write(tmp_path / ".venv" / "lib" / "dep.py", "import os\n")
    assert find_missing([tmp_path]) == []


def test_find_missing_accepts_explicit_files(tmp_path: Path) -> None:
    bad = _write(tmp_path / "bad.py", "import os\n")
    assert find_missing([bad]) == [bad]


def test_main_succeeds_when_every_file_has_the_header(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path / "ok.py", f"{HEADER}\n")
    assert check_spdx_headers.main(["prog", str(tmp_path)]) == 0
    assert capsys.readouterr().err == ""


def test_main_reports_every_file_without_the_header(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _write(tmp_path / "a.py", "import os\n")
    _write(tmp_path / "b.py", "import sys\n")
    assert check_spdx_headers.main(["prog", str(tmp_path)]) == 1
    error = capsys.readouterr().err
    assert "a.py: missing the header" in error
    assert "b.py: missing the header" in error


def test_main_requires_a_path(capsys: pytest.CaptureFixture[str]) -> None:
    assert check_spdx_headers.main(["prog"]) == 2
    assert "usage: prog" in capsys.readouterr().err


def test_main_rejects_a_missing_path(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert check_spdx_headers.main(["prog", str(tmp_path / "missing")]) == 2
    assert "no such file or directory" in capsys.readouterr().err


def test_the_repository_sources_have_the_header() -> None:
    root = Path(__file__).resolve().parents[2]
    assert find_missing([root / "src", root / "tests", root / "scripts"]) == []
