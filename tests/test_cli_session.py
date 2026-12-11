# SPDX-License-Identifier: Apache-2.0
"""The device a `run` takes, until the session itself exists (ADR-0035, ADR-0038)."""

import pytest
from typer.testing import CliRunner, Result

from bombarda.cli import app
from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.infrastructure.platforms import PlatformSettings
from tests.fakes.cli import use_platform
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher
from tests.fakes.platform import FakePlatformFactory

_RUNNER = CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1", "BOMBARDA_MODEL": None})
_RUN = ["-p", "com.example.app", "--blind", "--seed", "42"]
_STUB = "Error: `bombarda run` is not implemented yet (backlog M3-8).\n"


class _Setup:
    """A fake platform with the given devices connected and an emulator that can be started."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *serials: str,
        failure: PortError | None = None,
    ) -> None:
        emulator = FakeDevice(device_info("emulator-5554"))
        self.launcher = FakeEmulatorLauncher(emulator, failure=failure)
        connected = [FakeDevice(device_info(serial)) for serial in serials]
        driver = FakeDeviceDriver(*connected, emulator)
        factory = FakePlatformFactory(driver, self.launcher)
        self.settings: list[PlatformSettings] = []

        def make_factory(settings: PlatformSettings) -> FakePlatformFactory:
            self.settings.append(settings)
            return factory

        use_platform(monkeypatch, make_factory)


def _run(*args: str) -> Result:
    return _RUNNER.invoke(app, [*_RUN, *args])


def _using(result: Result) -> str:
    (line,) = [line for line in result.stdout.splitlines() if line.startswith("Using:")]
    return line.removeprefix("Using:").strip()


@pytest.mark.parametrize("args", [[], ["--device", "R5CT000000"]], ids=["detected", "requested"])
def test_a_connected_device_is_used_and_no_emulator_started(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    setup = _Setup(monkeypatch, "R5CT000000")

    result = _run(*args)

    assert result.exit_code == 2
    assert _using(result) == "R5CT000000 (already connected)"
    assert result.stderr == _STUB
    assert setup.launcher.starts == 0


def test_without_a_device_an_emulator_is_started_and_stopped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    setup = _Setup(monkeypatch)

    result = _run()

    assert result.exit_code == 2
    assert _using(result) == "emulator-5554 (started by Bombarda, which stops it)"
    assert result.stderr == f"no device is ready: starting an emulator\n{_STUB}"
    assert (setup.launcher.starts, setup.launcher.stops) == (1, 1)


@pytest.mark.parametrize("connected", [[], ["other"]], ids=["nothing", "another"])
def test_a_requested_device_that_is_missing_is_one_line_and_starts_nothing(
    monkeypatch: pytest.MonkeyPatch, connected: list[str]
) -> None:
    setup = _Setup(monkeypatch, *connected)

    result = _run("--device", "wanted")

    assert result.exit_code == 2
    assert result.stderr == "Error: device wanted is not connected or not ready\n"
    assert setup.launcher.starts == 0


def test_several_devices_need_a_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    setup = _Setup(monkeypatch, "R5CT000000", "emulator-5556")

    result = _run()

    assert result.exit_code == 2
    assert result.stderr == (
        "Error: several devices are ready (R5CT000000, emulator-5556): "
        "pass --device with one of them\n"
    )
    assert setup.launcher.starts == 0


@pytest.mark.parametrize(
    "failure", [PortError("there is no AVD"), DeviceUnavailable("it did not boot")]
)
def test_a_start_that_fails_exits_2(monkeypatch: pytest.MonkeyPatch, failure: PortError) -> None:
    _Setup(monkeypatch, failure=failure)

    result = _run()

    assert result.exit_code == 2
    assert result.stderr == f"no device is ready: starting an emulator\nError: {failure}\n"


def test_a_refused_flag_contacts_no_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    setup = _Setup(monkeypatch)

    result = _run("--duration", "0")

    assert result.exit_code == 2
    assert setup.settings == []
    assert setup.launcher.starts == 0


def test_the_avd_of_the_file_reaches_the_platform(
    monkeypatch: pytest.MonkeyPatch, tmp_path_factory: pytest.TempPathFactory
) -> None:
    config = tmp_path_factory.mktemp("config") / "config.toml"
    config.write_text('[emulator]\navd = "Pixel"\n', encoding="utf-8")
    setup = _Setup(monkeypatch)

    _run("--config", str(config))

    assert setup.settings == [PlatformSettings(virtual_device="Pixel")]
