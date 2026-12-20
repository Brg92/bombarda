# SPDX-License-Identifier: Apache-2.0
"""The fake sentinel honors the contract of `CrashSentinel` and `CrashWatch`."""

from datetime import UTC, datetime

import pytest

from bombarda.domain.crash import CaptureGap
from bombarda.domain.identity import PackageName
from tests.contracts.crash_sentinel import CrashSentinelContract, CrashSentinelHarness
from tests.fakes.crash_sentinel import FakeCrashSentinel, FakeCrashWatch
from tests.fakes.device import FakeDevice, ProcessState
from tests.fakes.device_driver import FakeDeviceDriver


class FakeCrashSentinelHarness(CrashSentinelHarness):
    def __init__(self) -> None:
        self.app = PackageName("com.example.app")
        self.permission = "android.permission.CAMERA"
        self._fake = FakeDevice(apps=[self.app])
        self.sentinel = FakeCrashSentinel(self._fake)
        self.driver = FakeDeviceDriver(self._fake)
        self.device = self._fake.info.id

    async def crash(self, message: str) -> None:
        assert self._fake.state(self.app) is ProcessState.RUNNING
        self._fake.crash(self.app, message=message)

    async def settle(self) -> None:
        """Nothing to wait for: the fake reports a crash as it happens."""

    async def lose_capture(self) -> None:
        self._fake.disconnect()


class TestFakeCrashSentinel(CrashSentinelContract):
    @pytest.fixture
    def harness(self) -> CrashSentinelHarness:
        return FakeCrashSentinelHarness()


@pytest.mark.asyncio
async def test_the_fake_hands_a_gap_over_in_order() -> None:
    harness = FakeCrashSentinelHarness()
    watch = await harness.sentinel.open(harness.device, harness.app, {})
    assert isinstance(watch, FakeCrashWatch)
    gap = CaptureGap(datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 1, 0, 0, 5, tzinfo=UTC), 1)
    events = watch.events()

    watch.report_gap(gap)
    await watch.close()

    assert [event async for event in events] == [gap]
