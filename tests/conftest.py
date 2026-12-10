# SPDX-License-Identifier: Apache-2.0
"""Configuration shared by every test.

Git hooks and `git rebase --exec` export GIT_DIR and other GIT_* variables, which override both
`git -C` and the working directory: a `git init` meant for a temporary directory then rewrites
the real repository. All of them are removed from the environment of the test run, so that no
subprocess started by a test can inherit them. This is done on import rather than in a fixture to
cover test collection and fixtures of every scope too. A test that needs one sets it itself.

Every test also gets a home and a configuration directory of its own, so that none reads the
configuration of the developer running it (ADR-0034).
"""

import os

import pytest

for _name in [name for name in os.environ if name.startswith("GIT_")]:
    del os.environ[_name]


@pytest.fixture(autouse=True)
def isolated_user_configuration(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Point `HOME` and `XDG_CONFIG_HOME` to an empty temporary directory."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))
