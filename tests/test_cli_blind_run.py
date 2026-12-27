# SPDX-License-Identifier: Apache-2.0
"""`run --blind` from the flags to the exit code, over fakes (ADR-0058)."""

import os
import signal
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from bombarda.application.run_session import BlindSession
from bombarda.application.session.outcome import SessionOutcome
from bombarda.cli import app, commands
from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import PortError
from bombarda.domain.events import EndReason
from tests.fakes.cli import clean_outcome, use_platform, use_sessions
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.emulator_launcher import FakeEmulatorLauncher
from tests.fakes.platform import FakePlatformFactory

_RUNNER = CliRunner(env={"COLUMNS": "200", "NO_COLOR": "1", "BOMBARDA_MODEL": None})
_RUN = ["-p", "com.example.app", "--blind", "--seed", "42"]


def _emulator(monkeypatch: pytest.MonkeyPatch) -> FakeEmulatorLauncher:
    launcher = FakeEmulatorLauncher(FakeDevice(device_info("emulator-5554")))
    factory = FakePlatformFactory(launcher=launcher)
    use_platform(monkeypatch, lambda _: factory)
    return launcher


def _run(*args: str) -> Result:
    return _RUNNER.invoke(app, [*_RUN, *args])


@pytest.mark.parametrize(
    ("outcome", "code"),
    [
        (clean_outcome(), 0),
        (clean_outcome(has_findings=True), 1),
        (clean_outcome(reason=EndReason.ERROR, has_findings=True, error="gone"), 2),
        (clean_outcome(reason=EndReason.CRASH_LOOP), 3),
    ],
    ids=["clean", "findings", "error", "inconclusive"],
)
def test_the_exit_code_is_that_of_the_outcome(
    monkeypatch: pytest.MonkeyPatch, outcome: SessionOutcome, code: int
) -> None:
    launcher = _emulator(monkeypatch)
    use_sessions(monkeypatch, outcome)

    result = _run()

    assert result.exit_code == code
    assert launcher.stops == 1


def test_an_error_end_says_why_on_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    _emulator(monkeypatch)
    use_sessions(monkeypatch, clean_outcome(reason=EndReason.ERROR, error="lost\x1b[2J"))

    result = _run()

    assert "Session ended" not in result.stderr
    assert "Note: the session failed: lost\\x1b[2J\n" in result.stdout
    assert result.stderr.endswith("Error: lost\\x1b[2J\n")


def test_the_emulator_is_stopped_after_the_session(monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = _emulator(monkeypatch)
    sessions = use_sessions(monkeypatch)
    stopped: list[int] = []

    async def during() -> None:
        stopped.append(launcher.stops)

    sessions.during = during

    _run("--maxima")

    assert stopped == [0]
    assert launcher.stops == 1
    (made,) = sessions.made
    assert made["device"] == device_info("emulator-5554")


def test_the_summary_follows_the_session_and_ends_with_the_seed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _emulator(monkeypatch)
    use_sessions(monkeypatch)

    result = _run()

    lines = result.stdout.splitlines()
    start = lines.index("Running a light session for 3 min: Ctrl+C stops it")
    assert lines[start + 1].startswith("Session ended: ")
    assert "Commands:   12 executed" in lines
    assert lines[-1] == "Seed:       42"


def test_the_start_of_the_session_is_announced(monkeypatch: pytest.MonkeyPatch) -> None:
    _emulator(monkeypatch)
    use_sessions(monkeypatch)

    result = _run("--maxima", "-t", "7")

    assert "Running a maxima session for 7 min: Ctrl+C stops it\n" in result.stdout


def test_an_apk_is_installed_by_the_session(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _emulator(monkeypatch)
    sessions = use_sessions(monkeypatch)
    apk = tmp_path / "app.apk"
    apk.write_bytes(b"")

    result = _RUNNER.invoke(app, ["-a", str(apk), "--blind"])

    assert result.exit_code == 0, result.output
    assert len(sessions.made) == 1


def test_model_navigation_is_refused_without_any_device_contact(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class Watched(FakeDeviceDriver):
        calls = 0

        async def list_devices(self) -> Sequence[DeviceInfo]:
            Watched.calls += 1
            return await super().list_devices()

    launcher = FakeEmulatorLauncher(FakeDevice(device_info("emulator-5554")))
    made: list[object] = []

    def make_factory(_: object) -> FakePlatformFactory:
        made.append(None)
        return FakePlatformFactory(Watched(launcher.emulator), launcher)

    use_platform(monkeypatch, make_factory)

    result = _RUNNER.invoke(app, ["-p", "com.example.app", "--model", "ollama/x"])

    assert result.exit_code == 2
    assert result.stdout == ""
    assert result.stderr == (
        "Error: navigation with a model is not implemented yet (backlog M5): run with --blind\n"
    )
    assert (made, Watched.calls, launcher.starts) == ([], 0, 0)


def test_an_error_before_the_session_is_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    launcher = FakeEmulatorLauncher(
        FakeDevice(device_info("emulator-5554")), failure=PortError("no AVD")
    )
    use_platform(monkeypatch, lambda _: FakePlatformFactory(launcher=launcher))
    sessions = use_sessions(monkeypatch)

    result = _run()

    assert result.exit_code == 2
    assert result.stderr.endswith("Error: no AVD\n")
    assert sessions.made == []


@pytest.mark.parametrize(
    ("number", "code"), [(signal.SIGINT, 130), (signal.SIGTERM, 143)], ids=["INT", "TERM"]
)
def test_a_signal_during_the_session_interrupts_it_and_wins_over_the_outcome(
    monkeypatch: pytest.MonkeyPatch, number: signal.Signals, code: int
) -> None:
    launcher = _emulator(monkeypatch)
    sessions = use_sessions(monkeypatch, clean_outcome(has_findings=True))

    async def during() -> None:
        import asyncio

        os.kill(os.getpid(), number)
        os.kill(os.getpid(), signal.SIGHUP)
        # Cancelled here, and failed, if a signal cancelled the work.
        await asyncio.sleep(0.05)

    sessions.during = during
    previous = {each: signal.getsignal(each) for each in (signal.SIGINT, signal.SIGTERM)}

    result = _run()

    assert result.exit_code == code
    assert sessions.interrupts == 2
    assert result.stdout.endswith("Seed:       42\n")
    assert launcher.stops == 1
    assert result.stderr.endswith(f"Interrupted by {number.name}\n")
    assert {each: signal.getsignal(each) for each in previous} == previous


def test_the_session_of_run_is_the_real_one() -> None:
    assert commands.BlindSession is BlindSession


# A whole session over fakes, in a process of its own: the app is installed, and the process
# says when it has been launched.
_SESSION = """
from dataclasses import replace
from bombarda import cli
from bombarda.cli import commands
from bombarda.domain.commands import LaunchAppCommand
from bombarda.domain.identity import PackageName
from bombarda.domain.ports import StaticAnalyzer
from tests.fakes.crash_sentinel import FakeCrashSentinel
from tests.fakes.device import FakeDevice, device_info
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.dummy_app import DUMMY_APP, PACKAGE
from tests.fakes.emulator_launcher import FakeEmulatorLauncher
from tests.fakes.platform import FakePlatformFactory


class Analyzer(StaticAnalyzer):
    async def analyze(self, artifact):
        return DUMMY_APP


def launched(command, index):
    if isinstance(command, LaunchAppCommand):
        print("launched", flush=True)


emulator = FakeDevice(device_info("emulator-5554"), apps=[PACKAGE])
driver = FakeDeviceDriver(emulator)
driver.reactions.append(launched)
factory = FakePlatformFactory(
    driver, FakeEmulatorLauncher(emulator), analyzer=Analyzer(),
    sentinel=FakeCrashSentinel(emulator),
)
compose = commands.compose
commands.compose = lambda options: compose(options, {"android": lambda settings: factory})
cli.app()
"""


def test_an_interrupted_run_tears_its_session_down_and_exits_130() -> None:
    command = [sys.executable, "-c", _SESSION, "-p", "dev.bombarda.dummy", "--blind"]
    with subprocess.Popen(
        command,
        cwd=Path(__file__).resolve().parents[1],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    ) as process:
        try:
            assert process.stdout is not None
            while (line := process.stdout.readline()) != "launched\n":
                assert line, "the run ended before it launched the app"
            process.send_signal(signal.SIGINT)
            shown, errors = process.communicate(timeout=20)
        finally:
            process.kill()

    assert process.returncode == 130, errors
    assert "Session ended: " in shown
    assert "Note: the findings are those up to the interruption\n" in shown
    assert errors.endswith("Interrupted by SIGINT\n")
    assert "Traceback" not in errors
