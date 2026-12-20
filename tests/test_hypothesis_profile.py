# SPDX-License-Identifier: Apache-2.0
"""The test suite runs Hypothesis without a per-example deadline."""

import pytest
from hypothesis import settings


def test_the_loaded_settings_have_no_deadline() -> None:
    assert settings().deadline is None


def test_the_bombarda_profile_is_active_unless_another_one_was_asked_for(
    request: pytest.FixtureRequest,
) -> None:
    if request.config.getoption("hypothesis_profile"):
        pytest.skip("a profile was chosen on the command line")

    assert settings.get_current_profile_name() == "bombarda"
