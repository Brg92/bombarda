# SPDX-License-Identifier: Apache-2.0
"""`AndroidDriver` over a fake transport."""

import logging

import pytest

from bombarda.domain.commands import BackCommand, KillProcessCommand, SendIntentCommand
from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.intent import IntentSpec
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


def app_entry(name: str, version_name: str, version_code: int) -> str:
    """One package as it is left in the cut dump."""
    return (
        f"  Package [{name}] (1a2b3c):\n"
        f"    versionCode={version_code} minSdk=26 targetSdk=36\n"
        f"    versionName={version_name}\n"
    )


async def test_lists_the_third_party_apps_by_name_with_their_versions() -> None:
    phone = FakeAdbDevice(
        "SERIAL1",
        packages="package:org.example.other\npackage:com.example.app\npackage:com.example.new\n",
        versions=app_entry("com.example.app", "1.4.2", 42)
        + app_entry("com.example.system", "16", 36)
        + app_entry("org.example.other", "2.0", 7),
    )

    apps = await AndroidDriver(FakeAdbTransport(phone)).list_apps(DeviceId("SERIAL1"))

    assert apps == [
        InstalledApp(PackageName("com.example.app"), "1.4.2", 42),
        InstalledApp(PackageName("com.example.new"), None, None),
        InstalledApp(PackageName("org.example.other"), "2.0", 7),
    ]


@pytest.mark.parametrize(
    "dump",
    ["", app_entry("com.example.system", "16", 36)],
    ids=["empty", "only other packages"],
)
async def test_warns_when_the_dump_has_no_entry_for_any_listed_app(
    dump: str, caplog: pytest.LogCaptureFixture
) -> None:
    phone = FakeAdbDevice("SERIAL1", packages="package:com.example.app\n", versions=dump)

    with caplog.at_level(logging.WARNING):
        apps = await AndroidDriver(FakeAdbTransport(phone)).list_apps(DeviceId("SERIAL1"))

    assert apps == [InstalledApp(PackageName("com.example.app"), None, None)]
    assert "SERIAL1" in caplog.text
    assert "no entry for any listed app" in caplog.text


@pytest.mark.parametrize(
    ("packages", "dump"),
    [
        ("", ""),
        (
            "package:com.example.app\npackage:com.example.new\n",
            app_entry("com.example.app", "1.0", 1),
        ),
    ],
    ids=["no app", "one app of two"],
)
async def test_does_not_warn_when_there_is_nothing_wrong_with_the_whole_dump(
    packages: str, dump: str, caplog: pytest.LogCaptureFixture
) -> None:
    phone = FakeAdbDevice("SERIAL1", packages=packages, versions=dump)

    with caplog.at_level(logging.WARNING):
        await AndroidDriver(FakeAdbTransport(phone)).list_apps(DeviceId("SERIAL1"))

    assert not caplog.records


async def test_lists_no_app_on_a_device_without_third_party_apps() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("emulator-5554"))

    assert await AndroidDriver(transport).list_apps(DeviceId("emulator-5554")) == []


async def test_does_not_take_an_error_of_the_device_for_an_empty_list() -> None:
    phone = FakeAdbDevice("SERIAL1", packages="cmd: Can't find service: package")

    with pytest.raises(PortError, match="find service"):
        await AndroidDriver(FakeAdbTransport(phone)).list_apps(DeviceId("SERIAL1"))


@pytest.mark.parametrize(
    "devices",
    [(), (FakeAdbDevice("SERIAL1", failure=DeviceUnavailable("gone")),)],
    ids=["unknown", "vanished"],
)
async def test_cannot_list_the_apps_of_a_device_out_of_reach(
    devices: tuple[FakeAdbDevice, ...],
) -> None:
    with pytest.raises(DeviceUnavailable):
        await AndroidDriver(FakeAdbTransport(*devices)).list_apps(DeviceId("SERIAL1"))


async def test_starts_the_server_before_it_lists_the_apps() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1"), answers=False)

    await AndroidDriver(transport).list_apps(DeviceId("SERIAL1"))

    assert transport.started_with == ["/usr/bin/adb"]


async def test_cannot_list_the_apps_without_a_server() -> None:
    transport = FakeAdbTransport(answers=False, adb=None)

    with pytest.raises(PortError, match="bombarda doctor"):
        await AndroidDriver(transport).list_apps(DeviceId("SERIAL1"))


async def test_names_the_task_of_each_operation_still_missing() -> None:
    driver = AndroidDriver(FakeAdbTransport())
    device, app = DeviceId("SERIAL1"), PackageName("com.example.app")

    for command, task in (
        (KillProcessCommand(), "M3"),
        (SendIntentCommand(IntentSpec(action="android.intent.action.VIEW")), "M3"),
        (BackCommand(), "M4"),
    ):
        with pytest.raises(NotImplementedError, match=task):
            await driver.execute(device, app, command, {})


@pytest.mark.asyncio
async def test_says_which_devices_are_not_ready(caplog: pytest.LogCaptureFixture) -> None:
    driver = AndroidDriver(FakeAdbTransport(FakeAdbDevice("R5CT000000", state="unauthorized")))

    assert await driver.list_devices() == []

    assert "not using device R5CT000000: it is unauthorized" in caplog.text


@pytest.mark.parametrize(
    "state",
    [
        "no permissions (user in plugdev group; are your udev rules wrong?); "
        "see [http://developer.android.com/tools/device.html]",
        "no permissions",
    ],
    ids=["explained", "bare"],
)
async def test_names_the_state_of_a_device_without_permissions(
    state: str, caplog: pytest.LogCaptureFixture
) -> None:
    transport = FakeAdbTransport(FakeAdbDevice("????", state=state))

    with caplog.at_level(logging.WARNING):
        assert await AndroidDriver(transport).list_devices() == []

    assert caplog.messages == [
        "not using device ????: it is no permissions; add a udev rule for it, see `bombarda doctor`"
    ]
