# SPDX-License-Identifier: Apache-2.0
"""`bombarda doctor` on the command line (ADR-0039), over a fake platform."""

import asyncio
import contextlib
import os
import signal
import threading
import time
from collections.abc import Generator
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from bombarda import cli
from bombarda.application.doctor import DoctorReport
from bombarda.cli import commands, compose
from bombarda.cli.compose import DEFAULT_PLATFORMS, compose_doctor
from bombarda.cli.render import render_report, use_color
from bombarda.domain.diagnostics import (
    AdbDeviceState,
    AdbServerReport,
    CheckResult,
    CheckStatus,
    ToolReport,
)
from bombarda.domain.ports import HostDiagnostics
from bombarda.infrastructure.platforms import PlatformSettings
from bombarda.infrastructure.platforms.android.diagnostics import AndroidDiagnostics
from tests.fakes.adb_transport import FakeAdbTransport
from tests.fakes.diagnostics import FakeHostDiagnostics
from tests.fakes.host_tools import SDK, FakeMachine, FakeTools
from tests.fakes.llm import FakeLlmEndpointProbe
from tests.fakes.platform import FakePlatformFactory

_RUNNER = CliRunner(env={"COLUMNS": "200", "BOMBARDA_MODEL": None, "NO_COLOR": None})
_OLLAMA = "http://127.0.0.1:11434"


class _Platform(FakePlatformFactory):
    def __init__(self, diagnostics: HostDiagnostics) -> None:
        super().__init__()
        self._host = diagnostics

    def host_diagnostics(self) -> HostDiagnostics:
        return self._host


def _use(
    monkeypatch: pytest.MonkeyPatch,
    host: HostDiagnostics | None = None,
    models: FakeLlmEndpointProbe | None = None,
) -> FakeLlmEndpointProbe:
    diagnostics = host or FakeHostDiagnostics()
    probe = models or FakeLlmEndpointProbe({_OLLAMA: ["qwen2.5:7b"]})

    def make_factory(settings: PlatformSettings) -> _Platform:
        return _Platform(diagnostics)

    monkeypatch.setattr(commands, "DEFAULT_PLATFORMS", {"android": make_factory})
    monkeypatch.setattr(compose, "HttpEndpointProbe", lambda: probe)
    return probe


def _doctor(*args: str, **env: str) -> Result:
    return _RUNNER.invoke(cli.app, ["doctor", *args], env=env)


def _lines(result: Result, name: str) -> list[str]:
    return [line for line in result.stdout.splitlines() if line[9:19].rstrip() == name]


def test_prints_one_line_for_each_check_and_a_summary(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch)

    result = _doctor(BOMBARDA_MODEL="ollama/qwen2.5:7b")

    assert result.exit_code == 0, result.output
    lines = result.stdout.splitlines()
    assert lines[0] == "ok       adb         1.0.41 (37.0.3) at /sdk/platform-tools/adb"
    assert lines[-1] == "0 errors, 0 warnings"
    assert len(lines) == 12
    assert result.stderr == ""


def test_writes_the_fix_under_the_line_and_warnings_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    host = FakeHostDiagnostics(devices=(AdbDeviceState("SERIAL1", "unauthorized"),))
    _use(monkeypatch, host)

    result = _doctor(BOMBARDA_MODEL="ollama/qwen2.5:7b")

    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    position = lines.index("warning  device      SERIAL1: unauthorized")
    assert lines[position + 1] == " " * 21 + "accept the USB debugging prompt on the device"
    assert lines[-1] == "0 errors, 1 warning"


def test_an_error_exits_2(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, FakeHostDiagnostics(adb_report=ToolReport()))

    result = _doctor()

    assert result.exit_code == 2
    assert _lines(result, "adb") == ["error    adb         not found on PATH"]
    assert result.stdout.splitlines()[-1] == "1 error, 1 warning"


@pytest.mark.parametrize("port", ["0", "65536", "99999", "-1", "abc", ""])
def test_a_bad_server_port_is_one_clean_error(port: str, monkeypatch: pytest.MonkeyPatch) -> None:
    def no_transport() -> FakeAdbTransport:
        raise AssertionError("the transport was made")

    host = AndroidDiagnostics(
        FakeTools(),
        FakeMachine(),
        no_transport,
        {"ANDROID_HOME": SDK, "ANDROID_ADB_SERVER_PORT": port},
    )
    _use(monkeypatch, host)

    result = _doctor()

    assert result.exit_code == 2
    assert _lines(result, "adb server") == [
        f"error    adb server  ANDROID_ADB_SERVER_PORT is not a port number: {port!r}"
    ]
    assert "Traceback" not in result.output


def test_checks_the_file_named_by_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    url = "http://127.0.0.1:12000"
    probe = _use(monkeypatch, models=FakeLlmEndpointProbe({url: ["qwen2.5:7b"]}))
    config = tmp_path / "my.toml"
    config.write_text(f'[llm]\nmodel = "ollama/qwen2.5:7b"\napi_base = "{url}"\n')
    config.chmod(0o600)

    result = _doctor("--config", str(config))

    assert result.exit_code == 0, result.output
    assert _lines(result, "config") == [f"ok       config      {config}"]
    assert _lines(result, "model") == [
        f"ok       model       ollama/qwen2.5:7b (from the configuration file): "
        f"listed by {url}/api/tags"
    ]
    assert probe.requested == [url]


def test_the_variable_comes_before_the_file_and_drops_its_endpoint(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    probe = _use(monkeypatch)
    config = tmp_path / "my.toml"
    config.write_text('[llm]\nmodel = "openai/a"\napi_base = "http://127.0.0.1:1/v1"\n')

    result = _doctor("-c", str(config), BOMBARDA_MODEL="ollama/qwen2.5:7b")

    assert "(from BOMBARDA_MODEL)" in _lines(result, "model")[0]
    assert probe.requested == [_OLLAMA]


def test_reads_the_default_file(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch)
    path = Path(os.environ["XDG_CONFIG_HOME"], "bombarda", "config.toml")

    absent = _doctor()
    path.parent.mkdir(parents=True)
    path.write_text('[llm]\nmodel = "ollama/qwen2.5:7b"\n')
    path.chmod(0o600)
    present = _doctor()

    assert _lines(absent, "config") == [f"ok       config      no file at {path}: defaults apply"]
    assert _lines(present, "config") == [f"ok       config      {path}"]
    assert "(from the configuration file)" in _lines(present, "model")[0]


def test_an_invalid_file_is_an_error_line_and_the_other_checks_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    probe = _use(monkeypatch)
    config = tmp_path / "bad.toml"
    config.write_text("[llm]\nkey = 1\n")

    result = _doctor("--config", str(config))

    assert result.exit_code == 2
    assert _lines(result, "config") == [f"error    config      {config}: llm.key: not supported"]
    assert _lines(result, "kvm") == ["ok       kvm         /dev/kvm is usable"]
    assert probe.requested == []


@pytest.mark.parametrize(
    ("name", "message"),
    [("missing.toml", "--config: no such file"), ("config.yaml", "--config must be a .toml file")],
)
def test_a_config_flag_that_breaks_the_rule_ends_the_command(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, name: str, message: str
) -> None:
    _use(monkeypatch)

    result = _doctor("--config", str(tmp_path / name))

    assert result.exit_code == 2
    assert message in result.stderr
    assert result.stdout == ""


def test_what_a_host_says_stays_on_its_line(monkeypatch: pytest.MonkeyPatch) -> None:
    host = FakeHostDiagnostics(devices=(AdbDeviceState("A\x1b[31m\nB\udcff", "device"),))
    _use(monkeypatch, host)

    result = _doctor()

    assert _lines(result, "device") == ["ok       device      A\\x1b[31m\\nB\\udcff: device"]


def test_has_no_colour_when_the_output_is_not_a_terminal(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _use(monkeypatch, FakeHostDiagnostics(adb_report=ToolReport()))

    assert "\x1b" not in _doctor().stdout


@pytest.mark.parametrize(
    ("terminal", "environ", "color"),
    [
        (True, {}, True),
        (True, {"NO_COLOR": ""}, True),
        (True, {"NO_COLOR": "1"}, False),
        (False, {}, False),
    ],
)
def test_colours_only_a_terminal_without_no_color(
    terminal: bool, environ: dict[str, str], color: bool
) -> None:
    assert use_color(terminal=terminal, environ=environ) is color


def test_colours_the_word_and_keeps_it() -> None:
    report = DoctorReport(tuple(CheckResult("kvm", status, "x", "y") for status in CheckStatus))

    plain = render_report(report, color=False)
    colored = render_report(report, color=True)

    assert "\x1b" not in plain
    for status, code in (("ok", "32"), ("warning", "33"), ("error", "31")):
        assert f"\x1b[{code}m{status}" in colored


_SIGNALS = pytest.mark.parametrize(
    ("number", "code"),
    [(signal.SIGHUP, 129), (signal.SIGINT, 130), (signal.SIGTERM, 143)],
    ids=["SIGHUP", "SIGINT", "SIGTERM"],
)


@pytest.fixture(autouse=True)
def default_handlers() -> Generator[None]:
    """The handlers of a process started from a shell, restored after the test."""
    defaults = {
        signal.SIGHUP: signal.SIG_DFL,
        signal.SIGINT: signal.default_int_handler,
        signal.SIGTERM: signal.SIG_DFL,
    }
    previous = {number: signal.signal(number, handler) for number, handler in defaults.items()}
    yield
    for number, handler in previous.items():
        signal.signal(number, handler)


@_SIGNALS
def test_a_stop_signal_cancels_the_checks_and_exits_128_plus_it(
    number: signal.Signals, code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    ended: list[bool] = []

    class Interrupted(FakeHostDiagnostics):
        async def adb(self) -> ToolReport:
            try:
                os.kill(os.getpid(), number)
                await asyncio.sleep(5)
            finally:
                ended.append(True)
            raise AssertionError("not cancelled")

    _use(monkeypatch, Interrupted())

    result = _doctor()

    assert result.exit_code == code
    assert ended == [True]
    assert result.stdout == ""
    assert result.stderr == f"Interrupted by {number.name}\n"
    assert result.exception is None or isinstance(result.exception, SystemExit)


@_SIGNALS
def test_a_second_signal_does_not_cut_the_teardown_short(
    number: signal.Signals, code: int, monkeypatch: pytest.MonkeyPatch
) -> None:
    finished = threading.Event()

    def stop_the_program() -> None:
        # What `run_blocking` does in its thread (ADR-0053).
        time.sleep(0.5)
        finished.set()

    def signal_again() -> None:
        for again in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
            os.kill(os.getpid(), again)

    class Interrupted(FakeHostDiagnostics):
        async def adb(self) -> ToolReport:
            thread = asyncio.get_running_loop().run_in_executor(None, stop_the_program)
            try:
                os.kill(os.getpid(), number)
                await asyncio.shield(thread)
            except asyncio.CancelledError:
                # The other checks end at once, and the use case with them: this one is
                # still stopping its program when the second signals come.
                threading.Timer(0.2, signal_again).start()
                with contextlib.suppress(asyncio.CancelledError):
                    await asyncio.wait({thread})
                raise
            raise AssertionError("not cancelled")

    _use(monkeypatch, Interrupted())

    result = _doctor()

    assert result.exit_code == code
    assert finished.is_set()
    assert result.stderr == f"Interrupted by {number.name}\n"


def test_a_signal_ignored_at_start_stays_ignored(monkeypatch: pytest.MonkeyPatch) -> None:
    class Hangup(FakeHostDiagnostics):
        async def adb(self) -> ToolReport:
            os.kill(os.getpid(), signal.SIGHUP)
            await asyncio.sleep(0.01)
            return await super().adb()

    _use(monkeypatch, Hangup())
    signal.signal(signal.SIGHUP, signal.SIG_IGN)

    result = _doctor()

    assert result.exit_code == 0
    assert result.stdout.splitlines()[-1].startswith("0 errors, ")
    assert result.stderr == ""
    assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN


def test_ctrl_c_before_the_checks_exits_130_without_a_traceback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def interrupt(config: Path | None) -> object:
        raise KeyboardInterrupt

    _use(monkeypatch)
    monkeypatch.setattr(commands, "doctor_inputs", interrupt)

    result = _doctor()

    assert result.exit_code == 130
    assert result.output == ""


def test_a_run_without_a_signal_writes_nothing_on_stderr(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch)

    result = _doctor()

    assert result.exit_code == 0
    assert result.stderr == ""


def test_a_remote_server_is_named_and_not_started(monkeypatch: pytest.MonkeyPatch) -> None:
    server = AdbServerReport("adb.example.test:5037", answers=False, local=False)
    _use(monkeypatch, FakeHostDiagnostics(server=server))

    result = _doctor()

    assert result.exit_code == 2
    assert "no answer from adb.example.test:5037" in result.stdout


@pytest.mark.real_android_adapters
def test_composing_contacts_nothing() -> None:
    use_case = compose_doctor(DEFAULT_PLATFORMS, FakeLlmEndpointProbe())

    assert use_case is not None


def test_a_configuration_file_others_can_read_is_a_warning_with_the_fix(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _use(monkeypatch)
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")
    config.chmod(0o644)

    result = _doctor("--config", str(config), BOMBARDA_MODEL="ollama/qwen2.5:7b")

    assert result.exit_code == 0, result.output
    [line] = _lines(result, "config")
    assert line.startswith("warning")
    assert f"chmod 600 {config}" in result.stdout
    assert result.stdout.splitlines()[-1] == "0 errors, 1 warning"


def test_a_private_configuration_file_is_fine(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _use(monkeypatch)
    config = tmp_path / "config.toml"
    config.write_text("", encoding="utf-8")
    config.chmod(0o600)

    result = _doctor("--config", str(config), BOMBARDA_MODEL="ollama/qwen2.5:7b")

    assert result.stdout.splitlines()[-1] == "0 errors, 0 warnings"
