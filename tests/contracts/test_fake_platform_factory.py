# SPDX-License-Identifier: Apache-2.0
"""The fake platform honors the contract of `PlatformFactory`."""

import pytest

from bombarda.domain.ports import PlatformFactory
from tests.contracts.platform_factory import PlatformFactoryContract
from tests.fakes.platform import FakePlatformFactory


class TestFakePlatformFactory(PlatformFactoryContract):
    @pytest.fixture
    def factory(self) -> PlatformFactory:
        return FakePlatformFactory()
