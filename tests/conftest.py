# SPDX-License-Identifier: Apache-2.0
"""Configuration shared by every test.

Git hooks and `git rebase --exec` export GIT_DIR and other GIT_* variables, which override both
`git -C` and the working directory: a `git init` meant for a temporary directory then rewrites
the real repository. All of them are removed from the environment of the test run, so that no
subprocess started by a test can inherit them. This is done on import rather than in a fixture to
cover test collection and fixtures of every scope too. A test that needs one sets it itself.

Every test also gets a home and a configuration directory of its own, so that none reads the
configuration of the developer running it (ADR-0034).

No test gets the Android adapters from the factory unless a device or an AVD was named for the
opt-in tests, so that a test that forgets its fakes cannot reach the phone or start an emulator.
A test of what the factory builds, which does no I/O, opts out with the `real_android_adapters`
marker. Subprocesses are not covered.
"""

import os
from typing import NoReturn

import pytest
from hypothesis import settings

from bombarda.domain.ports import PlatformFactory
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory

for _name in [name for name in os.environ if name.startswith("GIT_")]:
    del os.environ[_name]

# Hypothesis deadlines fail at random on a loaded machine and say nothing about the code under test.
# `--hypothesis-profile` still overrides this profile.
settings.register_profile("bombarda", deadline=None)
settings.load_profile("bombarda")


@pytest.fixture(autouse=True)
def isolated_user_configuration(
    tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Point `HOME` and `XDG_CONFIG_HOME` to an empty temporary directory."""
    home = tmp_path_factory.mktemp("home")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(home / ".config"))


def _refuse_real_adapter(factory: AndroidPlatformFactory) -> NoReturn:
    pytest.fail(
        "a test asked for a real Android adapter: use fakes, or name a device or an AVD with "
        "BOMBARDA_TEST_DEVICE or BOMBARDA_TEST_AVD"
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "real_android_adapters: lets the test build the adapters of AndroidPlatformFactory",
    )


@pytest.fixture(autouse=True)
def no_real_android_adapters(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Make `AndroidPlatformFactory` fail the test instead of building an adapter."""
    if os.environ.get("BOMBARDA_TEST_DEVICE") or os.environ.get("BOMBARDA_TEST_AVD"):
        return
    if request.node.get_closest_marker("real_android_adapters"):
        return
    # Every adapter of the port, so that a new one is covered without a change here.
    for method in PlatformFactory.__abstractmethods__:
        monkeypatch.setattr(AndroidPlatformFactory, method, _refuse_real_adapter)
