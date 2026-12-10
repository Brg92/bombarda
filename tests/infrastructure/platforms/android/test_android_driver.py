# SPDX-License-Identifier: Apache-2.0
"""`AndroidDriver` over a fake transport."""

import logging
from pathlib import Path

import pytest

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.commands import LaunchAppCommand
from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport, getprop

pytestmark = pytest.mark.asyncio

PHONE = getprop(
    ro__build__version__sdk="29",
    ro__product__model="Phone",
    ro__product__cpu__abilist="arm64-v8a,armeabi-v7a,armeabi",
    ro__hardware="qcom",
)
EMULATOR = getprop(
    ro__build__version__sdk="36",
    ro__product__model="sdk_gphone64_x86_64",
    ro__product__cpu__abilist="x86_64,arm64-v8a",
    ro__boot__qemu="1",
    ro__hardware="ranchu",
)
OLD_PHONE = getprop(
    ro__build__version__sdk="19",
    ro__product__model="Old phone",
    ro__product__cpu__abi="armeabi-v7a",
    ro__product__cpu__abi2="armeabi",
)


async def test_describes_a_phone_on_usb_and_an_emulator() -> None:
    transport = FakeAdbTransport(
        FakeAdbDevice("SERIAL1", PHONE),
        FakeAdbDevice("emulator-5554", EMULATOR, probe="2000\n/system/xbin/su"),
    )

    assert await AndroidDriver(transport).list_devices() == [
        DeviceInfo(
            id=DeviceId("SERIAL1"),
            kind=DeviceKind.PHYSICAL,
            link=DeviceLink.USB,
            model="Phone",
            os_api_level=29,
            rooted=False,
            abis=("arm64-v8a", "armeabi-v7a", "armeabi"),
        ),
        DeviceInfo(
            id=DeviceId("emulator-5554"),
            kind=DeviceKind.VIRTUAL,
            link=DeviceLink.LOCAL,
            model="sdk_gphone64_x86_64",
            os_api_level=36,
            rooted=True,
            abis=("x86_64", "arm64-v8a"),
        ),
    ]


async def test_describes_an_old_device_without_an_abi_list() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", OLD_PHONE, probe="0"))

    (device,) = await AndroidDriver(transport).list_devices()

    assert device.abis == ("armeabi-v7a", "armeabi")
    assert device.rooted


@pytest.mark.parametrize(
    ("serial", "link"),
    [
        ("192.0.2.17:5555", DeviceLink.NETWORK),
        ("adb-SERIAL1-AbCd12._adb-tls-connect._tcp", DeviceLink.NETWORK),
        ("127.0.0.1:5555", DeviceLink.LOCAL),
    ],
)
async def test_describes_a_device_reached_over_a_socket(serial: str, link: DeviceLink) -> None:
    transport = FakeAdbTransport(FakeAdbDevice(serial, PHONE))

    (device,) = await AndroidDriver(transport).list_devices()

    assert (device.id, device.link) == (DeviceId(serial), link)


@pytest.mark.parametrize("state", ["unauthorized", "offline", "recovery", "sideload"])
async def test_skips_a_device_that_is_not_ready_without_reading_it(state: str) -> None:
    transport = FakeAdbTransport(
        FakeAdbDevice("SERIAL1", state=state), FakeAdbDevice("SERIAL2", PHONE)
    )

    devices = await AndroidDriver(transport).list_devices()

    assert [device.id.value for device in devices] == ["SERIAL2"]
    assert transport.read == ["SERIAL2"]


async def test_skips_a_device_that_vanishes_while_it_is_read() -> None:
    transport = FakeAdbTransport(
        FakeAdbDevice("SERIAL1", failure=DeviceUnavailable("gone")),
        FakeAdbDevice("SERIAL2", PHONE),
    )

    devices = await AndroidDriver(transport).list_devices()

    assert [device.id.value for device in devices] == ["SERIAL2"]


@pytest.mark.parametrize("properties", ["", getprop(ro__build__version__sdk="Tiramisu"), "garbage"])
async def test_skips_and_logs_a_device_whose_answers_are_unusable(
    properties: str, caplog: pytest.LogCaptureFixture
) -> None:
    transport = FakeAdbTransport(
        FakeAdbDevice("SERIAL1", properties), FakeAdbDevice("SERIAL2", PHONE)
    )

    with caplog.at_level(logging.WARNING):
        devices = await AndroidDriver(transport).list_devices()

    assert [device.id.value for device in devices] == ["SERIAL2"]
    assert "SERIAL1" in caplog.text


async def test_does_not_hide_a_failure_of_the_server() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", failure=PortError("server gone")))

    with pytest.raises(PortError, match="server gone"):
        await AndroidDriver(transport).list_devices()


async def test_does_not_start_a_server_that_answers() -> None:
    transport = FakeAdbTransport()

    assert await AndroidDriver(transport).list_devices() == []
    assert transport.started_with == []


async def test_starts_the_server_with_the_adb_of_the_system() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", PHONE), answers=False)

    devices = await AndroidDriver(transport).list_devices()

    assert transport.started_with == ["/usr/bin/adb"]
    assert len(devices) == 1


@pytest.mark.parametrize(
    "transport",
    [
        FakeAdbTransport(answers=False, adb=None),
        FakeAdbTransport(answers=False, host="192.0.2.1"),
        FakeAdbTransport(answers=False, start_failure=PortError("exit status 1")),
    ],
    ids=["no adb", "server on another host", "adb does not work"],
)
async def test_says_what_to_do_when_there_is_no_server(transport: FakeAdbTransport) -> None:
    with pytest.raises(PortError, match=r"platform-tools or run `bombarda doctor`"):
        await AndroidDriver(transport).list_devices()

    assert transport.started_with == []


async def test_names_the_task_of_each_operation_still_missing() -> None:
    driver = AndroidDriver(FakeAdbTransport())
    device, app = DeviceId("SERIAL1"), PackageName("com.example.app")

    with pytest.raises(NotImplementedError, match="M2-2"):
        await driver.list_apps(device)
    with pytest.raises(NotImplementedError, match="M2-6"):
        await driver.install(device, AppArtifact(Path("app.apk")))
    with pytest.raises(NotImplementedError, match="M2-6"):
        await driver.fetch_artifact(device, app, Path())
    with pytest.raises(NotImplementedError, match="M3"):
        await driver.execute(device, app, LaunchAppCommand(), {})
    with pytest.raises(NotImplementedError, match="M3"):
        await driver.is_running(device, app)


@pytest.mark.asyncio
async def test_says_which_devices_are_not_ready(caplog: pytest.LogCaptureFixture) -> None:
    driver = AndroidDriver(FakeAdbTransport(FakeAdbDevice("R5CT000000", state="unauthorized")))

    assert await driver.list_devices() == []

    assert "not using device R5CT000000: it is unauthorized" in caplog.text
