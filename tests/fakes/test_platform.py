# SPDX-License-Identifier: Apache-2.0
"""What the fake platform offers application tests beyond the contract."""

import pytest

from tests.fakes.device import FakeDevice
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.platform import FakePlatformFactory


@pytest.mark.asyncio
async def test_hands_out_the_driver_it_is_given() -> None:
    device = FakeDevice()
    driver = FakeDeviceDriver(device)

    made = FakePlatformFactory(driver).device_driver()

    assert made is driver
    assert await made.list_devices() == [device.info]


@pytest.mark.asyncio
async def test_has_no_device_by_default() -> None:
    assert await FakePlatformFactory().device_driver().list_devices() == []
