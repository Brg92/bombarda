# SPDX-License-Identifier: Apache-2.0
import pytest

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.installed_app import InstalledApp

APP = PackageName("com.example.app")


@pytest.mark.parametrize("version_code", [0, 42, None])
def test_accepts_a_version_code_that_is_not_negative_or_unknown(version_code: int | None) -> None:
    assert InstalledApp(APP, "1.0", version_code).version_code == version_code


def test_accepts_an_unknown_version_name() -> None:
    assert InstalledApp(APP, None, None).version_name is None


def test_rejects_a_negative_version_code() -> None:
    with pytest.raises(InvariantViolation, match="negative"):
        InstalledApp(APP, "1.0", -1)
