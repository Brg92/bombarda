# SPDX-License-Identifier: Apache-2.0
"""DeviceKind, DeviceLink and DeviceInfo."""

import dataclasses

import pytest

from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import DeviceId


def make_device(*, os_api_level: int = 36) -> DeviceInfo:
    return DeviceInfo(
        id=DeviceId("emulator-5554"),
        kind=DeviceKind.VIRTUAL,
        link=DeviceLink.LOCAL,
        model="Pixel 9",
        os_api_level=os_api_level,
        rooted=False,
        abis=("x86_64",),
    )


def test_the_api_level_is_at_least_one() -> None:
    assert make_device(os_api_level=1).os_api_level == 1
    with pytest.raises(InvariantViolation):
        make_device(os_api_level=0)


def test_a_device_cannot_change() -> None:
    device = make_device()

    with pytest.raises(dataclasses.FrozenInstanceError):
        device.rooted = True  # pyright: ignore[reportAttributeAccessIssue] - the point of the test
