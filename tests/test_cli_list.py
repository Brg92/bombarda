# SPDX-License-Identifier: Apache-2.0
"""`bombarda list`: what it prints, where and with which exit code (ADR-0038)."""

from collections.abc import Sequence
from functools import partial

import pytest
from typer.testing import CliRunner, Result

from bombarda import cli
from bombarda.cli import app, compose_listing
from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.ports import DeviceDriver, PlatformFactory
from bombarda.infrastructure.platforms import PlatformSettings
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport, getprop
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.platform import FakePlatformFactory

_RUNNER = CliRunner(env={"COLUMNS": "200", "NO_COLOR": None})
_APP = PackageName("com.example.app")
_NO_DEVICE = (
    "No device is ready. Connect one, or start a session with `bombarda run`, "
    "which starts an emulator.\n"
)


def _use(monkeypatch: pytest.MonkeyPatch, driver: DeviceDriver) -> None:
    """Make `list` assemble over `driver` instead of the Android platform."""

    class Factory(FakePlatformFactory):
        def device_driver(self) -> DeviceDriver:
            return driver

    def make_factory(settings: PlatformSettings) -> PlatformFactory:
        return Factory()

    platforms = {"android": make_factory}
    monkeypatch.setattr(cli, "compose_listing", partial(compose_listing, platforms))


def _list(**environment: str) -> Result:
    return _RUNNER.invoke(app, ["list"], env=environment)


def _device(serial: str, *apps: tuple[str, str | None, int | None]) -> FakeDevice:
    device = FakeDevice(device_info(serial), [PackageName(name) for name, _, _ in apps])
    device.versions = {PackageName(name): (version, code) for name, version, code in apps}
    return device


def test_without_a_device_it_says_so_and_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    factory = FakePlatformFactory()
    monkeypatch.setattr(
        cli, "compose_listing", partial(compose_listing, {"android": lambda _: factory})
    )

    result = _list()

    assert result.exit_code == 0
    assert result.stdout == _NO_DEVICE
    assert result.stderr == ""
    assert factory.launcher.starts == 0


def test_the_devices_that_are_not_ready_show_as_warnings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport = FakeAdbTransport(
        FakeAdbDevice("R5CT000000", state="unauthorized"),
        FakeAdbDevice("emulator-5554", state="offline"),
    )
    _use(monkeypatch, AndroidDriver(transport))

    result = _list()

    assert result.exit_code == 0
    assert result.stdout == _NO_DEVICE
    assert result.stderr == (
        "Warning: not using device R5CT000000: it is unauthorized; "
        "accept the USB debugging prompt on the device\n"
        "Warning: not using device emulator-5554: it is offline; "
        "reconnect it, or restart adb yourself\n"
    )


def test_a_ready_device_of_adb_is_listed_with_its_apps(monkeypatch: pytest.MonkeyPatch) -> None:
    transport = FakeAdbTransport(
        FakeAdbDevice(
            "R5CT000000",
            getprop(ro__product__model="Pixel 9", ro__build__version__sdk="37"),
            packages="package:com.example.app\n",
            versions="  Package [com.example.app] (1a2b):\n"
            "    versionCode=45 minSdk=24 targetSdk=36\n"
            "    versionName=1.2.3\n",
        )
    )
    _use(monkeypatch, AndroidDriver(transport))

    result = _list()

    assert result.exit_code == 0
    assert result.stdout == (
        "R5CT000000: Pixel 9, API 37, physical, usb\n  com.example.app  1.2.3 (45)\n"
    )
    assert result.stderr == ""


def test_each_device_has_a_heading_and_its_apps_in_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = _device(
        "first",
        ("com.example.app", "1.0", 1),
        ("com.example.longer.name", None, None),
        ("org.name.only", "2.0", None),
        ("org.name.void", None, 7),
    )
    _use(monkeypatch, FakeDeviceDriver(first, _device("second")))

    result = _list()

    assert result.exit_code == 0
    assert result.stdout.splitlines() == [
        "first: Fake, API 36, virtual, local",
        "  com.example.app          1.0 (1)",
        "  com.example.longer.name  -",
        "  org.name.only            2.0",
        "  org.name.void            - (7)",
        "",
        "second: Fake, API 36, virtual, local",
        "  No third-party apps",
    ]


def test_a_version_name_stays_text_on_its_line(monkeypatch: pytest.MonkeyPatch) -> None:
    name = "[bold]1.0[/bold]\x1b[31m\r\n\u2028\u202e:smiley:"
    _use(monkeypatch, FakeDeviceDriver(_device("one", ("com.example.app", name, 1))))

    result = _list()

    assert result.stdout.splitlines()[1] == (
        "  com.example.app  [bold]1.0[/bold]\\x1b[31m\\r\\n\\u2028\\u202e:smiley: (1)"
    )


@pytest.mark.parametrize("environment", [{}, {"NO_COLOR": "1"}], ids=["pipe", "no-color"])
def test_a_long_name_is_printed_whole_and_without_colors(
    monkeypatch: pytest.MonkeyPatch, environment: dict[str, str]
) -> None:
    name = "com.example." + "very." * 40 + "long"
    _use(monkeypatch, FakeDeviceDriver(_device("one", (name, "1.0", 1))))

    result = _list(COLUMNS="40", **environment)

    assert result.stdout.splitlines()[1] == f"  {name}  1.0 (1)"
    assert "\x1b" not in result.stdout


def test_a_device_that_fails_does_not_hide_the_others(monkeypatch: pytest.MonkeyPatch) -> None:
    class Unplugged(FakeDeviceDriver):
        async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]:
            if device.value == "first":
                raise DeviceUnavailable("device first cannot be reached:\nclosed")
            return await super().list_apps(device)

    devices = (_device("first"), _device("second", (_APP.value, "1.0", 1)))
    _use(monkeypatch, Unplugged(*devices))

    result = _list()

    assert result.exit_code == 2
    assert result.stdout.splitlines() == [
        "first: Fake, API 36, virtual, local",
        "",
        "second: Fake, API 36, virtual, local",
        "  com.example.app  1.0 (1)",
    ]
    assert result.stderr == "Error: first: device first cannot be reached:\\nclosed\n"


def test_a_server_that_cannot_be_reached_is_one_line_and_exits_2(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    transport = FakeAdbTransport(answers=False, adb=None)
    _use(monkeypatch, AndroidDriver(transport))

    result = _list()

    assert result.exit_code == 2
    assert result.stdout == ""
    (line,) = result.stderr.splitlines()
    assert line.startswith("Error: ")


def test_a_failed_assembly_is_one_line_and_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse() -> DeviceDriver:
        raise PortError("the adapter cannot be made")

    monkeypatch.setattr(cli, "compose_listing", refuse)

    result = _list()

    assert result.exit_code == 2
    assert result.stderr == "Error: the adapter cannot be made\n"


@pytest.mark.real_android_adapters
def test_list_assembles_the_android_driver_without_device_contact() -> None:
    assert isinstance(compose_listing(), AndroidDriver)
