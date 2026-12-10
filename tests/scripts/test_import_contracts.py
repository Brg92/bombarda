# SPDX-License-Identifier: Apache-2.0
"""Tests for the architecture contracts declared under [tool.importlinter] in pyproject.toml.

Every test copies the package, the contract configuration and the custom contract into a
temporary directory, changes the copy and runs `lint-imports` there, as CI does. Nothing in the
repository is touched, and the contracts under test are the ones the repository really enforces.
"""

import os
import shutil
import subprocess
import sysconfig
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
LINT_IMPORTS = Path(sysconfig.get_path("scripts")) / "lint-imports"

LAYERS = "Dependency Rule: cli, config and infrastructure, application, domain"
DOMAIN = "Pure domain: standard library only (ADR-0005)"
TRANSPORT = "Android transport: no application or logic (ADR-0019)"
ADBUTILS = "adbutils is imported by the Android transport only"
SUBPROCESS = "subprocess is imported by the Android transport only"

TRANSPORT_DIR = "infrastructure/platforms/android/transport"
TRANSPORT_PACKAGE = "bombarda.infrastructure.platforms.android.transport"


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """A copy of what `lint-imports` reads."""
    ignore = shutil.ignore_patterns("__pycache__")
    shutil.copy(ROOT / "pyproject.toml", tmp_path)
    shutil.copytree(ROOT / "scripts", tmp_path / "scripts", ignore=ignore)
    shutil.copytree(ROOT / "src" / "bombarda", tmp_path / "src" / "bombarda", ignore=ignore)
    return tmp_path


def _add(project: Path, module: str, source: str) -> None:
    """Write a module, given as a path under the `bombarda` package, into the copy.

    New directories become packages: import-linter does not see a directory without __init__.py.
    """
    root = project / "src" / "bombarda"
    path = root / module
    path.parent.mkdir(parents=True, exist_ok=True)
    for package in path.parents:
        if package == root:
            break
        (package / "__init__.py").touch()
    path.write_text(f"# SPDX-License-Identifier: Apache-2.0\n{source}\n", encoding="utf-8")


def _lint(project: Path) -> subprocess.CompletedProcess[str]:
    # PYTHONPATH comes before the editable install, so the copy is analyzed, not the repository.
    # A wide terminal keeps each message on one line.
    env = os.environ | {"PYTHONPATH": str(project / "src"), "COLUMNS": "200"}
    return subprocess.run(
        [str(LINT_IMPORTS), "--no-cache", "--no-logo"],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )


def _broken(output: str) -> set[str]:
    contracts = (LAYERS, DOMAIN, TRANSPORT, ADBUTILS, SUBPROCESS)
    return {name for name in contracts if f"{name} BROKEN" in output}


def _assert_kept(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Contracts: 5 kept, 0 broken." in result.stdout


def test_the_repository_keeps_every_contract(project: Path) -> None:
    _assert_kept(_lint(project))


def test_the_allowed_imports_keep_every_contract(project: Path) -> None:
    _add(project, "domain/model/values.py", "")
    _add(
        project,
        "domain/model/rules.py",
        "from __future__ import annotations\n"
        "import dataclasses\n"
        "import os.path\n"
        "from collections.abc import Sequence\n"
        "from bombarda.domain.model import values\n"
        "from . import values as relative",
    )
    _add(
        project, "application/use_case.py", "from bombarda.domain.model import values\nimport rich"
    )
    _add(project, f"{TRANSPORT_DIR}/shell.py", "")
    _add(
        project,
        f"{TRANSPORT_DIR}/device.py",
        "import subprocess\n"
        "import click\n"
        "import adbutils\n"
        "from bombarda.domain.model import values\n"
        f"from {TRANSPORT_PACKAGE} import shell",
    )
    _add(
        project,
        "infrastructure/adapter.py",
        f"from bombarda.application import use_case\nfrom {TRANSPORT_PACKAGE} import device",
    )
    _add(project, "config.py", "from bombarda.domain.model import values")
    _add(
        project,
        "cli.py",
        "from bombarda import config\n"
        "from bombarda.domain.model import values\n"
        "from bombarda.application import use_case\n"
        "from bombarda.infrastructure import adapter",
    )

    _assert_kept(_lint(project))


@pytest.mark.parametrize(
    ("module", "source", "broken", "message"),
    [
        pytest.param(
            "domain/bad.py",
            "from bombarda import application",
            {LAYERS, DOMAIN},
            "bombarda.domain.bad is not allowed to import bombarda.application (l.2)",
            id="domain-imports-application",
        ),
        pytest.param(
            "domain/bad.py",
            "from bombarda import infrastructure",
            {LAYERS, DOMAIN},
            "bombarda.domain.bad is not allowed to import bombarda.infrastructure (l.2)",
            id="domain-imports-infrastructure",
        ),
        pytest.param(
            "application/bad.py",
            "from bombarda import infrastructure",
            {LAYERS},
            "bombarda.application is not allowed to import bombarda.infrastructure",
            id="application-imports-infrastructure",
        ),
        pytest.param(
            "infrastructure/bad.py",
            "from bombarda import cli",
            {LAYERS},
            "bombarda.infrastructure is not allowed to import bombarda.cli",
            id="infrastructure-imports-cli",
        ),
        pytest.param(
            "application/bad.py",
            "from bombarda import cli",
            {LAYERS},
            "bombarda.application is not allowed to import bombarda.cli",
            id="application-imports-cli",
        ),
        pytest.param(
            "domain/bad.py",
            "from bombarda import cli",
            {LAYERS, DOMAIN},
            "bombarda.domain is not allowed to import bombarda.cli",
            id="domain-imports-cli",
        ),
        pytest.param(
            "infrastructure/bad.py",
            "from bombarda import config",
            {LAYERS},
            "bombarda.infrastructure is not allowed to import bombarda.config",
            id="infrastructure-imports-config",
        ),
        pytest.param(
            "application/bad.py",
            "from bombarda import config",
            {LAYERS},
            "bombarda.application is not allowed to import bombarda.config",
            id="application-imports-config",
        ),
        pytest.param(
            "domain/bad.py",
            "from bombarda import config",
            {LAYERS, DOMAIN},
            "bombarda.domain is not allowed to import bombarda.config",
            id="domain-imports-config",
        ),
        pytest.param(
            "config.py",
            "from bombarda import infrastructure",
            {LAYERS},
            "bombarda.config is not allowed to import bombarda.infrastructure",
            id="config-imports-infrastructure",
        ),
    ],
)
def test_layer_violations(
    project: Path, module: str, source: str, broken: set[str], message: str
) -> None:
    _add(project, module, source)
    result = _lint(project)
    assert result.returncode == 1, result.stdout + result.stderr
    assert _broken(result.stdout) == broken
    assert message in result.stdout


def test_an_indirect_import_breaks_the_layers(project: Path) -> None:
    _add(project, "helpers.py", "from bombarda import infrastructure")
    _add(project, "application/bad.py", "from bombarda import helpers")
    result = _lint(project)
    assert result.returncode == 1, result.stdout + result.stderr
    assert _broken(result.stdout) == {LAYERS}


@pytest.mark.parametrize(
    ("module", "broken"),
    [
        pytest.param("infrastructure/bad.py", {LAYERS}, id="from-infrastructure"),
        pytest.param("application/bad.py", {LAYERS}, id="from-application"),
        pytest.param("domain/bad.py", {LAYERS, DOMAIN}, id="from-domain"),
    ],
)
def test_an_indirect_import_of_the_cli_breaks_the_layers(
    project: Path, module: str, broken: set[str]
) -> None:
    _add(project, "helpers.py", "from bombarda import cli")
    _add(project, module, "from bombarda import helpers")
    result = _lint(project)
    assert result.returncode == 1, result.stdout + result.stderr
    assert _broken(result.stdout) == broken
    assert "not allowed to import bombarda.cli" in result.stdout


@pytest.mark.parametrize(
    ("module", "source", "message"),
    [
        pytest.param(
            "domain/bad.py",
            "import click",
            "bombarda.domain.bad is not allowed to import click (l.2)",
            id="installed-library",
        ),
        pytest.param(
            "domain/bad.py",
            "from pydantic import BaseModel",
            "bombarda.domain.bad is not allowed to import pydantic (l.2)",
            id="library-not-installed",
        ),
        pytest.param(
            "domain/__init__.py",
            "import click",
            "bombarda.domain is not allowed to import click (l.2)",
            id="package-init",
        ),
        pytest.param(
            "domain/model/bad.py",
            "from typing import TYPE_CHECKING\nif TYPE_CHECKING:\n    import click",
            "bombarda.domain.model.bad is not allowed to import click (l.4)",
            id="type-checking-only",
        ),
        pytest.param(
            "domain/bad.py",
            "def load() -> None:\n    import click",
            "bombarda.domain.bad is not allowed to import click (l.3)",
            id="inside-a-function",
        ),
        pytest.param(
            "domain/bad.py",
            "import bombarda",
            "bombarda.domain.bad is not allowed to import bombarda (l.2)",
            id="package-root",
        ),
    ],
)
def test_domain_violations(project: Path, module: str, source: str, message: str) -> None:
    _add(project, module, source)
    result = _lint(project)
    assert result.returncode == 1, result.stdout + result.stderr
    assert _broken(result.stdout) == {DOMAIN}
    assert message in result.stdout


@pytest.mark.parametrize(
    ("source", "imported"),
    [
        pytest.param(
            "from bombarda import application", "bombarda.application", id="application-layer"
        ),
        pytest.param(
            "from bombarda.infrastructure.platforms.android import tree_pruner",
            "bombarda.infrastructure.platforms.android.tree_pruner",
            id="logic-module",
        ),
        pytest.param(
            "from bombarda.infrastructure import platforms",
            "bombarda.infrastructure.platforms",
            id="parent-package",
        ),
    ],
)
def test_transport_violations(project: Path, source: str, imported: str) -> None:
    _add(project, "infrastructure/platforms/android/tree_pruner.py", "")
    _add(project, f"{TRANSPORT_DIR}/bad.py", source)
    result = _lint(project)
    assert result.returncode == 1, result.stdout + result.stderr
    assert _broken(result.stdout) == {TRANSPORT}
    assert f"{TRANSPORT_PACKAGE}.bad is not allowed to import {imported} (l.2)" in result.stdout


@pytest.mark.parametrize(
    "module", ["application/bad.py", "infrastructure/platforms/android/bad.py"]
)
def test_adbutils_outside_the_transport(project: Path, module: str) -> None:
    _add(project, module, "import adbutils")
    result = _lint(project)
    assert result.returncode == 1, result.stdout + result.stderr
    assert _broken(result.stdout) == {ADBUTILS}
    assert "is not allowed to import adbutils" in result.stdout


@pytest.mark.parametrize(
    "module", ["application/bad.py", "infrastructure/platforms/android/bad.py", "cli_bad.py"]
)
def test_subprocess_outside_the_transport(project: Path, module: str) -> None:
    _add(project, module, "import subprocess")
    result = _lint(project)
    assert result.returncode == 1, result.stdout + result.stderr
    assert _broken(result.stdout) == {SUBPROCESS}
    assert "is not allowed to import subprocess" in result.stdout


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        pytest.param(
            "include_external_packages = true",
            "include_external_packages = false",
            "include_external_packages must be true",
            id="external-packages-off",
        ),
        pytest.param(
            'source_module = "bombarda.domain"',
            'source_module = "bombarda.domian"',
            "Module 'bombarda.domian' does not exist.",
            id="misspelt-source",
        ),
        pytest.param(
            'allowed_modules = ["bombarda.domain"]',
            'allowed_modules = ["bombarda.domian"]',
            "Module 'bombarda.domian' does not exist.",
            id="misspelt-allowed-module",
        ),
    ],
)
def test_a_misconfigured_contract_fails(project: Path, old: str, new: str, message: str) -> None:
    config = project / "pyproject.toml"
    text = config.read_text(encoding="utf-8")
    assert old in text
    config.write_text(text.replace(old, new), encoding="utf-8")
    result = _lint(project)
    assert result.returncode == 1, result.stdout + result.stderr
    assert message in result.stdout
