# SPDX-License-Identifier: Apache-2.0
"""Smoke test: the package and its layers are importable."""

import importlib
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "module",
    [
        "bombarda",
        "bombarda.domain",
        "bombarda.application",
        "bombarda.infrastructure",
    ],
)
def test_module_is_importable(module: str) -> None:
    assert importlib.import_module(module).__name__ == module


def test_every_directory_with_modules_is_a_package() -> None:
    # import-linter does not see a directory without __init__.py, so the modules in it would
    # escape the architecture contracts.
    root = Path(__file__).resolve().parents[1] / "src" / "bombarda"
    directories = {
        directory
        for module in root.rglob("*.py")
        for directory in module.parents
        if directory.is_relative_to(root)
    }
    assert [path for path in sorted(directories) if not (path / "__init__.py").is_file()] == []
