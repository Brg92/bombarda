# SPDX-License-Identifier: Apache-2.0
"""A `run` that asks for the device and the app, and how it says to repeat it (ADR-0043)."""

import shlex
from collections.abc import Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from bombarda import cli
from bombarda.cli import app
from bombarda.cli.flags import RunFlags
from bombarda.cli.render import repeat_command
from bombarda.domain.errors import CommandFailed
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.seed import Seed
from tests.fakes.cli import ScriptedLines, use_platform, use_terminal
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher
from tests.fakes.platform import FakePlatformFactory

_RUNNER = CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1", "BOMBARDA_MODEL": None})
_RUN = ["--blind", "--seed", "42"]
_STUB = "Error: `bombarda run` is not implemented yet (backlog M3-8).\n"
_APPS = (PackageName("com.example.notes"), PackageName("org.sample.camera"))


class _Setup:
    """A terminal with typed answers, devices with apps and an emulator that can be started."""

    def __init__(
        self,
        monkeypatch: pytest.MonkeyPatch,
        *serials: str,
        typed: Sequence[str | None] = (),
        apps: Sequence[PackageName] = _APPS,
        emulator_apps: Sequence[PackageName] = (),
        driver_type: type[FakeDeviceDriver] = FakeDeviceDriver,
    ) -> None:
        emulator = FakeDevice(device_info("emulator-5554"), apps=emulator_apps)
        self.launcher = FakeEmulatorLauncher(emulator)
        connected = [FakeDevice(device_info(serial), apps=apps) for serial in serials]
        factory = FakePlatformFactory(driver_type(*connected, emulator), self.launcher)
        use_platform(monkeypatch, lambda _: factory)
        use_terminal(monkeypatch)
        lines = ScriptedLines(*typed)
        monkeypatch.setattr(cli, "_terminal_lines", lambda: lines)


def _run(*args: str) -> Result:
    return _RUNNER.invoke(app, [*_RUN, *args])


def _repeat(result: Result) -> list[str]:
    (line,) = [line for line in result.stdout.splitlines() if "Repeat with:" in line]
    command = line.split("Repeat with: ", 1)[1]
    return shlex.split(command)


def test_the_app_is_asked_for_and_the_run_can_be_repeated(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _Setup(monkeypatch, "R5CT000000", typed=["camera"])

    result = _run()

    assert result.exit_code == 2
    assert result.stderr == _STUB
    assert "Target:     installed app org.sample.camera\n" in result.stdout
    assert _repeat(result) == [
        "bombarda", "-d", "R5CT000000", "-p", "org.sample.camera", "--seed", "42", "--blind",
    ]  # fmt: skip


def test_the_line_that_repeats_a_run_asks_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    _Setup(monkeypatch, "R5CT000000", "R5CT111111", typed=["2", "1"])
    first = _run()
    _Setup(monkeypatch, "R5CT000000", "R5CT111111")  # no answer is there to be read

    again = _RUNNER.invoke(app, _repeat(first)[1:])

    assert again.exit_code == 2
    assert again.stderr == _STUB
    assert "Target:     installed app com.example.notes\n" in again.stdout
    assert "Using:      R5CT111111 (already connected)\n" in again.stdout
    assert "Repeat with:" not in again.stdout


@pytest.mark.parametrize(
    ("target", "flag"), [("com.example.notes", "-p"), ("app.apk", "-a")], ids=["package", "apk"]
)
def test_with_a_target_only_the_device_is_asked_for(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, target: str, flag: str
) -> None:
    if flag == "-a":
        (tmp_path / target).write_bytes(b"")
        target = str(tmp_path / target)
    _Setup(monkeypatch, "R5CT000000", "R5CT111111", typed=["1"])

    result = _run(flag, target)

    assert "Device [1-2]: " in result.stdout
    assert "App [" not in result.stdout
    assert _repeat(result)[1:5] == ["-d", "R5CT000000", flag, target]


@pytest.mark.parametrize(
    "args", [["-p", "com.example.notes"], ["-d", "R5CT000000", "-p", "com.example.notes"]]
)
def test_a_run_with_nothing_to_choose_has_no_line_to_repeat_it(
    monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    _Setup(monkeypatch, "R5CT000000")

    result = _run(*args)

    assert result.stderr == _STUB
    assert "Repeat with:" not in result.stdout
    assert "Target:     installed app com.example.notes\n" in result.stdout


def test_a_missing_requested_device_is_not_replaced_by_a_question(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _Setup(monkeypatch, "R5CT000000", "R5CT111111")

    result = _run("--device", "wanted")

    assert result.exit_code == 2
    assert result.stderr == "Error: device wanted is not connected or not ready\n"


def test_outside_a_terminal_several_devices_are_still_an_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _Setup(monkeypatch, "R5CT000000", "R5CT111111")

    result = _run("-p", "com.example.notes", "--ci")

    assert result.exit_code == 2
    assert result.stderr == (
        "Error: several devices are ready (R5CT000000, R5CT111111): "
        "pass --device with one of them\n"
    )
    assert "Device [" not in result.stdout


def test_a_started_emulator_is_left_out_of_the_line(monkeypatch: pytest.MonkeyPatch) -> None:
    setup = _Setup(monkeypatch, typed=["1"], emulator_apps=_APPS)

    result = _run()

    assert _repeat(result)[1:3] == ["-p", "com.example.notes"]
    assert "-d" not in _repeat(result)
    assert "Note: -d is left out of that line: a started emulator gets a new serial\n" in (
        result.stderr
    )
    assert (setup.launcher.starts, setup.launcher.stops) == (1, 1)


def test_the_api_base_is_never_printed(monkeypatch: pytest.MonkeyPatch) -> None:
    _Setup(monkeypatch, "R5CT000000", typed=["1"])

    result = _RUNNER.invoke(
        app, ["--model", "ollama/x", "--api-base", "http://user:hunter2@localhost:1"]
    )

    assert "hunter2" not in result.stdout + result.stderr
    assert "--api-base" not in _repeat(result)
    assert (
        "Note: --api-base is left out of that line, as it may hold credentials: add it again\n"
        in result.stderr
    )


def test_an_api_base_that_was_not_typed_has_no_note(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    config = tmp_path / "config.toml"
    config.write_text('[llm]\nmodel = "ollama/x"\napi_base = "http://localhost:1"\n')
    _Setup(monkeypatch, "R5CT000000", typed=["1"])

    result = _RUNNER.invoke(app, ["--config", str(config)])

    assert result.stderr == _STUB
    # The model of the file is not added: with it typed, its `api_base` would no longer apply.
    assert "--model" not in _repeat(result)


@pytest.mark.parametrize(
    ("serials", "typed", "said"),
    [
        (["R5CT000000"], [None], "no choice made: the input ended"),
        (["R5CT000000", "R5CT111111"], [None], "no choice made: the input ended"),
        ([], [], "emulator-5554 has no third-party apps: pass --apk to install one"),
    ],
    ids=["at-the-app", "at-the-device", "no-apps"],
)
def test_without_a_choice_the_run_exits_2(
    monkeypatch: pytest.MonkeyPatch, serials: list[str], typed: list[str | None], said: str
) -> None:
    setup = _Setup(monkeypatch, *serials, typed=typed)

    result = _run()

    assert result.exit_code == 2
    assert result.stderr.endswith(f"Error: {said}\n")
    assert "Repeat with:" not in result.stdout
    assert setup.launcher.stops == setup.launcher.starts == (0 if serials else 1)


def test_the_end_of_the_input_stops_an_owned_emulator(monkeypatch: pytest.MonkeyPatch) -> None:
    setup = _Setup(monkeypatch, typed=[None], emulator_apps=_APPS)

    result = _run()

    assert result.exit_code == 2
    assert (setup.launcher.starts, setup.launcher.stops) == (1, 1)


def test_apps_that_cannot_be_read_are_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    class Broken(FakeDeviceDriver):
        async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]:
            raise CommandFailed("pm failed:\nsecond line")

    _Setup(monkeypatch, "R5CT000000", driver_type=Broken)

    result = _run()

    assert result.exit_code == 2
    assert result.stderr == (
        "Error: the apps of R5CT000000 cannot be read: pm failed:\\nsecond line; "
        "pass --apk to install one\n"
    )


def test_every_typed_flag_is_in_the_line_with_its_quotes() -> None:
    flags = RunFlags(
        apk=Path("my app's $1.apk"),
        maxima=True,
        blind=True,
        duration=7,
        model="local/a model",
        api_base="http://secret@localhost",
        config=Path("c.toml"),
        mapping=Path("map ping.txt"),
        source=Path("src"),
        save=True,
        out=Path("out dir"),
        polite=True,
        wipe=True,
        no_pin=True,
        no_redact=True,
    )

    line = repeat_command(flags, seed=Seed(9), device=DeviceId("[::1]:5555"), package=None)

    assert shlex.split(line) == [
        "bombarda", "-d", "[::1]:5555", "-a", "my app's $1.apk", "--duration", "7",
        "--seed", "9", "--model", "local/a model", "--config", "c.toml",
        "--mapping", "map ping.txt", "--source", "src", "--out", "out dir", "--maxima",
        "--blind", "--save", "--polite", "--wipe", "--no-pin", "--no-redact",
    ]  # fmt: skip


def test_what_cannot_be_printed_is_escaped_in_the_line() -> None:
    line = repeat_command(
        RunFlags(source=Path("a\x1b\udcff")), seed=Seed(1), device=None, package=_APPS[0]
    )

    assert line.isprintable()
    assert "\\x1b" in line
