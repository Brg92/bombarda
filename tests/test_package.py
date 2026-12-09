# SPDX-License-Identifier: Apache-2.0
"""Smoke test: the package and its layers are importable."""

import importlib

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
