# SPDX-License-Identifier: Apache-2.0
"""The AVDs the opt-in emulator tests see under an isolated `HOME`."""

import pytest

from tests.contracts.avd_home import avd_home


def test_points_to_the_avds_of_the_user() -> None:
    assert avd_home({"HOME": "/home/user"}) == "/home/user/.android/avd"


def test_takes_those_of_the_android_user_home_first() -> None:
    environ = {"HOME": "/home/user", "ANDROID_USER_HOME": "/elsewhere"}

    assert avd_home(environ) == "/elsewhere/avd"


@pytest.mark.parametrize(
    "variable", ["ANDROID_AVD_HOME", "ANDROID_EMULATOR_HOME", "ANDROID_SDK_HOME"]
)
def test_leaves_what_the_emulator_already_reads(variable: str) -> None:
    assert avd_home({"HOME": "/home/user", variable: "/elsewhere"}) is None


def test_an_empty_variable_names_no_location() -> None:
    environ = {"HOME": "/home/user", "ANDROID_AVD_HOME": "", "ANDROID_USER_HOME": ""}

    assert avd_home(environ) == "/home/user/.android/avd"


def test_sets_nothing_without_a_home() -> None:
    assert avd_home({}) is None
