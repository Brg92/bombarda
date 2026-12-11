# SPDX-License-Identifier: Apache-2.0
"""The guard of `conftest.py` that keeps a test away from real Android adapters."""

import os

import pytest

from bombarda.domain.ports import PlatformFactory
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory

_ADAPTERS = sorted(PlatformFactory.__abstractmethods__)


@pytest.mark.skipif(
    bool(os.environ.get("BOMBARDA_TEST_DEVICE") or os.environ.get("BOMBARDA_TEST_AVD")),
    reason="the guard is off when a device or an AVD is named",
)
@pytest.mark.parametrize("adapter", _ADAPTERS)
def test_asking_for_an_adapter_fails_the_test(adapter: str) -> None:
    with pytest.raises(pytest.fail.Exception, match="a real Android adapter"):
        getattr(AndroidPlatformFactory(), adapter)()


@pytest.mark.real_android_adapters
@pytest.mark.parametrize("adapter", _ADAPTERS)
def test_the_marker_lets_the_adapter_be_built(adapter: str) -> None:
    assert getattr(AndroidPlatformFactory(), adapter)() is not None
