# SPDX-License-Identifier: Apache-2.0
"""The Android platform honors the contract of `PlatformFactory`.

Making an adapter touches no device, so unlike the driver contract this one needs none.
"""

import pytest

from bombarda.domain.ports import PlatformFactory
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory
from tests.contracts.platform_factory import PlatformFactoryContract

pytestmark = pytest.mark.real_android_adapters  # built, never used on a device


class TestAndroidPlatformFactory(PlatformFactoryContract):
    @pytest.fixture
    def factory(self) -> PlatformFactory:
        return AndroidPlatformFactory()
