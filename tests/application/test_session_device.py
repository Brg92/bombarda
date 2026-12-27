# SPDX-License-Identifier: Apache-2.0
"""Which device a session uses, and when an emulator is started (ADR-0035, ADR-0043)."""

import asyncio

import pytest

from bombarda.application.session_device import SessionDevice, choose_device, session_device
from bombarda.application.target_selection import SelectionFailed
from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId
from tests.fakes.chooser import FakeTargetChooser
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher


def _device(device_id: str) -> FakeDevice:
    return FakeDevice(device_info(device_id))


def test_without_a_request_the_only_device_is_used() -> None:
    assert choose_device([device_info("only")], None) == DeviceId("only")


def test_several_devices_without_a_request_are_refused_by_serial() -> None:
    devices = [device_info("first"), device_info("second")]

    with pytest.raises(DeviceUnavailable, match=r"\(first, second\): pass --device"):
        choose_device(devices, None)


@pytest.mark.asyncio
async def test_several_devices_start_no_emulator() -> None:
    first, second, emulator = _device("first"), _device("second"), _device("emulator-5556")
    launcher = FakeEmulatorLauncher(emulator)

    with pytest.raises(DeviceUnavailable):
        async with session_device(FakeDeviceDriver(first, second, emulator), launcher):
            pass

    assert launcher.starts == 0


def test_a_requested_device_is_used_when_connected() -> None:
    devices = [device_info("first"), device_info("second")]

    assert choose_device(devices, DeviceId("second")) == DeviceId("second")


def test_without_any_device_an_emulator_is_needed() -> None:
    assert choose_device([], None) is None


@pytest.mark.parametrize("connected", [[], ["other"]])
def test_a_requested_device_that_is_not_connected_is_an_error(connected: list[str]) -> None:
    devices = [device_info(device_id) for device_id in connected]

    with pytest.raises(DeviceUnavailable, match="wanted"):
        choose_device(devices, DeviceId("wanted"))


@pytest.mark.asyncio
@pytest.mark.parametrize("serial", ["R5CT000000", "emulator-5554"])
async def test_a_connected_device_prevents_the_start(serial: str) -> None:
    connected, emulator = _device(serial), _device("emulator-5556")
    launcher = FakeEmulatorLauncher(emulator)
    driver = FakeDeviceDriver(connected, emulator)

    async with session_device(driver, launcher) as chosen:
        assert chosen == SessionDevice(device_info(serial), owned=False)

    assert launcher.starts == 0
    assert connected.connected


@pytest.mark.asyncio
async def test_an_absent_requested_device_starts_nothing() -> None:
    launcher = FakeEmulatorLauncher(_device("emulator-5554"))

    with pytest.raises(DeviceUnavailable):
        async with session_device(FakeDeviceDriver(), launcher, DeviceId("wanted")):
            pytest.fail("no device to enter the session with")

    assert launcher.starts == 0


@pytest.mark.asyncio
async def test_with_nothing_connected_an_emulator_is_started_and_stopped() -> None:
    emulator = _device("emulator-5554")
    launcher = FakeEmulatorLauncher(emulator)

    async with session_device(FakeDeviceDriver(emulator), launcher) as chosen:
        assert chosen == SessionDevice(device_info("emulator-5554"), owned=True)
        assert emulator.connected

    assert (launcher.starts, launcher.stops) == (1, 1)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [RuntimeError("boom"), asyncio.CancelledError()])
async def test_the_started_emulator_is_stopped_when_the_session_fails(
    error: BaseException,
) -> None:
    emulator = _device("emulator-5554")
    launcher = FakeEmulatorLauncher(emulator)

    with pytest.raises(type(error)):
        async with session_device(FakeDeviceDriver(emulator), launcher):
            raise error

    assert launcher.stops == 1


@pytest.mark.asyncio
async def test_a_failed_start_reaches_the_caller() -> None:
    launcher = FakeEmulatorLauncher(_device("emulator-5554"), PortError("no AVD"))

    with pytest.raises(PortError, match="no AVD"):
        async with session_device(FakeDeviceDriver(), launcher):
            pytest.fail("no device to enter the session with")


@pytest.mark.asyncio
async def test_the_chooser_picks_among_several_devices() -> None:
    first, second, emulator = _device("first"), _device("second"), _device("emulator-5556")
    launcher = FakeEmulatorLauncher(emulator)
    driver = FakeDeviceDriver(first, second, emulator)
    chooser = FakeTargetChooser("second")

    async with session_device(driver, launcher, chooser=chooser) as device:
        assert device == SessionDevice(device_info("second"), owned=False)

    assert chooser.devices_offered == [["first", "second"]]
    assert launcher.starts == 0


@pytest.mark.asyncio
async def test_a_chooser_that_makes_no_choice_starts_no_emulator() -> None:
    first, second, emulator = _device("first"), _device("second"), _device("emulator-5556")
    launcher = FakeEmulatorLauncher(emulator)
    driver = FakeDeviceDriver(first, second, emulator)

    with pytest.raises(SelectionFailed):
        async with session_device(driver, launcher, chooser=FakeTargetChooser()):
            pass

    assert launcher.starts == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("connected", "requested", "used", "owned"),
    [
        (["only"], None, "only", False),
        ([], None, "emulator-5556", True),
        (["first", "second"], "first", "first", False),
    ],
    ids=["one", "none", "requested"],
)
async def test_the_chooser_is_not_asked_without_a_choice_to_make(
    connected: list[str], requested: str | None, used: str, owned: bool
) -> None:
    emulator = _device("emulator-5556")
    launcher = FakeEmulatorLauncher(emulator)
    driver = FakeDeviceDriver(*(_device(serial) for serial in connected), emulator)
    chooser = FakeTargetChooser()
    wanted = None if requested is None else DeviceId(requested)

    async with session_device(driver, launcher, wanted, chooser) as device:
        assert device == SessionDevice(device_info(used), owned=owned)

    assert chooser.devices_offered == []


@pytest.mark.asyncio
async def test_a_missing_requested_device_is_not_replaced_by_a_choice() -> None:
    first, second, emulator = _device("first"), _device("second"), _device("emulator-5556")
    driver = FakeDeviceDriver(first, second, emulator)
    chooser = FakeTargetChooser("first")

    with pytest.raises(DeviceUnavailable, match="wanted"):
        async with session_device(
            driver, FakeEmulatorLauncher(emulator), DeviceId("wanted"), chooser
        ):
            pass

    assert chooser.devices_offered == []


@pytest.mark.asyncio
async def test_a_started_emulator_that_is_not_listed_is_an_error_and_is_stopped() -> None:
    launcher = FakeEmulatorLauncher(_device("emulator-5554"))

    with pytest.raises(DeviceUnavailable, match="emulator-5554"):
        async with session_device(FakeDeviceDriver(), launcher):
            pytest.fail("no device to enter the session with")

    assert launcher.stops == 1
