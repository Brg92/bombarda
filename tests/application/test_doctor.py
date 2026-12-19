# SPDX-License-Identifier: Apache-2.0
"""The statuses, the advice and the order of `doctor` (ADR-0039), over fake ports."""

from collections.abc import Mapping

import pytest

from bombarda.application.doctor import (
    ConfigState,
    DoctorCheckUseCase,
    DoctorLimits,
    DoctorReport,
    ModelChoice,
)
from bombarda.domain.diagnostics import (
    NO_USB_ACCESS,
    AdbDeviceState,
    AdbServerReport,
    BombardaEmulator,
    CheckResult,
    CheckStatus,
    JavaReport,
    RetraceReport,
    ToolReport,
)
from bombarda.domain.errors import DeviceUnavailable, PortError
from tests.fakes.diagnostics import FakeHostDiagnostics
from tests.fakes.llm import FakeLlmEndpointProbe

pytestmark = pytest.mark.asyncio

_OK = CheckStatus.OK
_WARNING = CheckStatus.WARNING
_ERROR = CheckStatus.ERROR

_CONFIG = ConfigState("/home/user/.config/bombarda/config.toml", found=True)
_OLLAMA = "http://127.0.0.1:11434"
_LOCAL_MODEL = ModelChoice("ollama/qwen2.5:7b", None, "BOMBARDA_MODEL")
_NAMES = (
    "adb",
    "adb server",
    "device",
    "aapt2",
    "java",
    "retrace",
    "config",
    "model",
    "emulator",
    "kvm",
    "emulators",
)


async def _report(
    host: FakeHostDiagnostics | None = None,
    models: FakeLlmEndpointProbe | None = None,
    config: ConfigState = _CONFIG,
    choice: ModelChoice = _LOCAL_MODEL,
    environ: Mapping[str, str] | None = None,
    limits: DoctorLimits | None = None,
) -> DoctorReport:
    use_case = DoctorCheckUseCase(
        host or FakeHostDiagnostics(),
        models or FakeLlmEndpointProbe({_OLLAMA: ["qwen2.5:7b"]}),
        limits,
    )
    return await use_case.run(config, choice, environ or {})


def _line(report: DoctorReport, name: str) -> CheckResult:
    (line,) = [result for result in report.results if result.name == name]
    return line


async def test_a_healthy_host_passes_every_check_in_a_fixed_order() -> None:
    report = await _report()

    assert tuple(result.name for result in report.results) == _NAMES
    assert {result.status for result in report.results} == {_OK}
    assert not report.failed


async def test_keeps_the_order_whatever_finishes_first() -> None:
    host = FakeHostDiagnostics(delays={"adb": 0.03, "adb_server": 0.02, "java": 0.01})

    report = await _report(host)

    assert tuple(result.name for result in report.results) == _NAMES


async def test_a_check_that_hangs_times_out_and_hides_no_other() -> None:
    host = FakeHostDiagnostics(hanging=frozenset({"aapt2", "retrace"}))

    report = await _report(host, limits=DoctorLimits(check=0.05, retrace=0.02))

    assert tuple(result.name for result in report.results) == _NAMES
    assert _line(report, "aapt2") == CheckResult(
        "aapt2",
        _WARNING,
        "timed out after 0.05 s",
        "run `bombarda doctor` again; if it repeats, check what hangs",
    )
    assert _line(report, "retrace").detail == "timed out after 0.02 s"
    assert _line(report, "java").status is _OK


@pytest.mark.parametrize(
    ("method", "name", "status"),
    [
        ("adb", "adb", _ERROR),
        ("adb_server", "adb server", _ERROR),
        ("adb_devices", "device", _ERROR),
        ("emulators_left_running", "emulators", _WARNING),
    ],
)
async def test_what_hangs_is_as_severe_as_its_check(
    method: str, name: str, status: CheckStatus
) -> None:
    report = await _report(
        FakeHostDiagnostics(hanging=frozenset({method})), limits=DoctorLimits(check=0.02)
    )

    assert _line(report, name).status is status
    assert "timed out after 0.02 s" in _line(report, name).detail


@pytest.mark.parametrize(
    ("adb", "detail"),
    [
        (ToolReport(), "not found on PATH"),
        (ToolReport("/sdk/adb", problem="exit code 1"), "/sdk/adb: exit code 1"),
    ],
)
async def test_adb_that_cannot_be_used_is_an_error(adb: ToolReport, detail: str) -> None:
    report = await _report(FakeHostDiagnostics(adb_report=adb))

    assert (_line(report, "adb").status, _line(report, "adb").detail) == (_ERROR, detail)
    assert report.failed
    assert report.count(_ERROR) == 1


async def test_a_local_server_that_does_not_run_is_only_a_warning() -> None:
    server = AdbServerReport("127.0.0.1:5037", answers=False, local=True)

    report = await _report(FakeHostDiagnostics(server=server))

    assert _line(report, "adb server").status is _WARNING
    assert "`adb start-server`" in _line(report, "adb server").advice
    assert _line(report, "device").detail == "not checked"
    assert not report.failed


@pytest.mark.parametrize(
    ("server", "detail"),
    [
        (
            AdbServerReport("adb.example.test:5037", answers=False, local=False),
            "no answer from adb.example.test:5037",
        ),
        (
            AdbServerReport("127.0.0.1", answers=False, local=True, problem="not a port"),
            "not a port",
        ),
    ],
)
async def test_a_server_that_no_session_could_use_is_an_error(
    server: AdbServerReport, detail: str
) -> None:
    report = await _report(FakeHostDiagnostics(server=server))

    assert _line(report, "adb server").detail == detail
    assert _line(report, "adb server").status is _ERROR
    assert _line(report, "device").status is _WARNING
    assert report.count(_ERROR) == 1


@pytest.mark.parametrize("failure", [PortError("refused"), DeviceUnavailable("timed out")])
async def test_a_server_that_cannot_list_the_devices_is_an_error(failure: PortError) -> None:
    report = await _report(FakeHostDiagnostics(listing_failure=failure))

    assert _line(report, "device").status is _ERROR
    assert _line(report, "device").detail == str(failure)
    assert "`adb kill-server`" in _line(report, "device").advice


@pytest.mark.parametrize(
    ("state", "advice"),
    [
        ("unauthorized", "accept the USB debugging prompt"),
        ("offline", "adb reconnect offline"),
        ("no permissions (udev); see [x]", "udev rules"),
        ("authorizing", "wait a few seconds"),
        ("connecting", "wait a few seconds"),
        ("recovery", "boot the device into Android"),
    ],
)
async def test_a_device_that_is_not_ready_is_a_warning_with_its_state(
    state: str, advice: str
) -> None:
    host = FakeHostDiagnostics(devices=(AdbDeviceState("SERIAL1", state),))

    report = await _report(host)

    line = _line(report, "device")
    assert (line.status, line.detail) == (_WARNING, f"SERIAL1: {state}")
    assert advice in line.advice
    assert not report.failed


async def test_each_device_has_its_line() -> None:
    devices = (AdbDeviceState("SERIAL1", "device"), AdbDeviceState("emulator-5554", "offline"))

    report = await _report(FakeHostDiagnostics(devices=devices))

    lines = [result for result in report.results if result.name == "device"]
    assert [(line.status, line.detail) for line in lines] == [
        (_OK, "SERIAL1: device"),
        (_WARNING, "emulator-5554: offline"),
    ]


async def test_no_device_is_a_warning() -> None:
    report = await _report(FakeHostDiagnostics(devices=()))

    assert _line(report, "device").detail == "no device connected"
    assert not report.failed


@pytest.mark.parametrize(
    ("aapt2", "detail"),
    [
        (ToolReport(), "not found"),
        (ToolReport("/sdk/aapt2", problem="exit code 1"), "/sdk/aapt2: exit code 1"),
    ],
)
async def test_aapt2_that_cannot_be_used_is_a_warning(aapt2: ToolReport, detail: str) -> None:
    report = await _report(FakeHostDiagnostics(aapt2_report=aapt2))

    assert (_line(report, "aapt2").status, _line(report, "aapt2").detail) == (_WARNING, detail)
    assert not report.failed


@pytest.mark.parametrize(
    ("java", "status", "detail"),
    [
        (JavaReport("/j", "17.0.1", major=17), _OK, "17.0.1 at /j"),
        (JavaReport("/j", "11.0.29", major=11), _WARNING, "11.0.29 at /j is older than 17"),
        (JavaReport("/j", "1.8.0_514", major=8), _WARNING, "1.8.0_514 at /j is older than 17"),
        (JavaReport(), _WARNING, "not found"),
        (JavaReport("/x/bin/java", problem="no bin/java"), _WARNING, "/x/bin/java: no bin/java"),
    ],
)
async def test_asks_for_java_17_or_later(
    java: JavaReport, status: CheckStatus, detail: str
) -> None:
    report = await _report(FakeHostDiagnostics(java_report=java))

    assert (_line(report, "java").status, _line(report, "java").detail) == (status, detail)
    assert not report.failed


async def test_retrace_without_the_launcher_names_the_fallback() -> None:
    fallback = RetraceReport("/sdk/d8.jar", "9.0.3", fallback=True)

    report = await _report(FakeHostDiagnostics(retrace_report=fallback))

    line = _line(report, "retrace")
    assert line.status is _WARNING
    assert line.detail == "9.0.3 from /sdk/d8.jar, a fallback without the official launcher"
    assert "Command-line Tools" in line.advice


@pytest.mark.parametrize(
    ("java", "advice"),
    [
        (JavaReport("/j", "21", major=21), "Command-line Tools"),
        (JavaReport("/j", "11", major=11), "Java"),
    ],
)
async def test_retrace_that_is_missing_or_fails_is_a_warning(java: JavaReport, advice: str) -> None:
    missing = await _report(FakeHostDiagnostics(java_report=java, retrace_report=RetraceReport()))
    failing = RetraceReport("/sdk/retrace", problem="exit code 1: requires JDK 17")
    failed = await _report(FakeHostDiagnostics(java_report=java, retrace_report=failing))

    assert _line(missing, "retrace").detail == "not found; only --mapping needs it"
    assert _line(failed, "retrace").detail == "/sdk/retrace: exit code 1: requires JDK 17"
    for report in (missing, failed):
        assert _line(report, "retrace").status is _WARNING
        assert advice in _line(report, "retrace").advice
        assert not report.failed


@pytest.mark.parametrize(
    ("config", "status", "detail"),
    [
        (_CONFIG, _OK, _CONFIG.path),
        (ConfigState("/c.toml", found=False), _OK, "no file at /c.toml: defaults apply"),
        (ConfigState("/c.toml", True, "/c.toml: llm: bad"), _ERROR, "/c.toml: llm: bad"),
    ],
)
async def test_a_configuration_file_that_cannot_be_used_is_an_error(
    config: ConfigState, status: CheckStatus, detail: str
) -> None:
    report = await _report(config=config)

    assert (_line(report, "config").status, _line(report, "config").detail) == (status, detail)
    assert report.failed is (status is _ERROR)


@pytest.mark.parametrize("mode", [0o600, 0o400, 0o700, 0o200, 0o000])
async def test_a_file_only_its_owner_can_read_is_fine(mode: int) -> None:
    report = await _report(config=ConfigState("/c.toml", True, mode=mode))

    assert (_line(report, "config").status, _line(report, "config").detail) == (_OK, "/c.toml")
    assert _line(report, "config").advice == ""


@pytest.mark.parametrize("mode", [0o640, 0o644, 0o604, 0o660, 0o666, 0o755, 0o004, 0o040])
async def test_a_file_that_others_can_read_is_a_warning_that_does_not_fail(mode: int) -> None:
    report = await _report(config=ConfigState("/home/u/c.toml", True, mode=mode))

    line = _line(report, "config")
    assert (line.status, line.detail) == (_WARNING, "/home/u/c.toml can be read by other users")
    assert line.advice == "chmod 600 /home/u/c.toml"
    assert not report.failed


async def test_the_advice_quotes_a_path_and_escapes_what_cannot_be_printed() -> None:
    report = await _report(config=ConfigState("/my dir/c\nx.toml", True, mode=0o644))

    line = _line(report, "config")
    assert line.advice == "chmod 600 '/my dir/c\\nx.toml'"
    assert line.detail == "/my dir/c\\nx.toml can be read by other users"


@pytest.mark.parametrize(
    "config",
    [
        ConfigState("/c.toml", found=False, mode=0o644),
        ConfigState("/c.toml", True, "/c.toml: bad", mode=0o644),
        ConfigState("/c.toml", found=True, mode=None),
    ],
    ids=["missing", "unusable", "mode-unknown"],
)
async def test_there_is_no_permission_warning_without_a_readable_file(
    config: ConfigState,
) -> None:
    report = await _report(config=config)

    assert _line(report, "config").status is not _WARNING
    assert "chmod" not in _line(report, "config").advice


async def test_a_bad_file_leaves_the_model_unchecked_unless_the_variable_names_one() -> None:
    config = ConfigState("/c.toml", True, "/c.toml: bad")
    models = FakeLlmEndpointProbe({_OLLAMA: ["qwen2.5:7b"]})

    unnamed = await _report(models=models, config=config, choice=ModelChoice())
    named = await _report(config=config)

    assert _line(unnamed, "model").detail == "not checked: the configuration file cannot be used"
    assert models.requested == []
    assert _line(named, "model").status is _OK


async def test_a_local_ollama_model_that_is_listed_passes() -> None:
    report = await _report()

    assert _line(report, "model").detail == (
        f"ollama/qwen2.5:7b (from BOMBARDA_MODEL): listed by {_OLLAMA}/api/tags"
    )


@pytest.mark.parametrize(
    ("model", "names", "status"),
    [
        ("ollama/qwen2.5", ["qwen2.5:latest"], _OK),
        ("ollama_chat/qwen2.5:7b", ["qwen2.5:7b"], _OK),
        ("ollama/qwen2.5", ["qwen2.5:7b"], _WARNING),
        ("ollama/qwen2.5:7b", [], _WARNING),
    ],
)
async def test_asks_ollama_whether_it_has_the_model(
    model: str, names: list[str], status: CheckStatus
) -> None:
    report = await _report(
        models=FakeLlmEndpointProbe({_OLLAMA: names}),
        choice=ModelChoice(model, None, "BOMBARDA_MODEL"),
    )

    line = _line(report, "model")
    assert line.status is status
    if status is _WARNING:
        assert line.advice == f"run `ollama pull {model.partition('/')[2]}`"


async def test_an_ollama_that_does_not_answer_is_a_warning() -> None:
    report = await _report(models=FakeLlmEndpointProbe())

    line = _line(report, "model")
    assert line.status is _WARNING
    assert line.detail.endswith(f"{_OLLAMA} does not answer")
    assert "ollama serve" in line.advice
    assert not report.failed


@pytest.mark.parametrize(
    ("api_base", "environ", "url"),
    [
        ("http://localhost:12000", {}, "http://localhost:12000"),
        ("http://[::1]:12000/ollama", {}, "http://[::1]:12000/ollama"),
        ("http://user:secret@127.0.0.1:12000/?key=secret", {}, "http://127.0.0.1:12000/"),
        (None, {"OLLAMA_API_BASE": "http://127.0.0.2:1"}, "http://127.0.0.2:1"),
        (None, {"OLLAMA_API_BASE": ""}, _OLLAMA),
    ],
)
async def test_asks_the_endpoint_a_session_would_use_without_its_credentials(
    api_base: str | None, environ: dict[str, str], url: str
) -> None:
    models = FakeLlmEndpointProbe({url: ["qwen2.5:7b"]})
    choice = ModelChoice("ollama/qwen2.5:7b", api_base, "the configuration file")

    report = await _report(models=models, choice=choice, environ=environ)

    assert models.requested == [url]
    assert _line(report, "model").status is _OK
    assert "secret" not in _line(report, "model").detail


@pytest.mark.parametrize(
    ("status", "check"),
    [(200, _OK), (401, _OK), (403, _OK), (404, _WARNING), (500, _WARNING), (302, _WARNING)],
)
async def test_asks_another_local_server_for_its_models(status: int, check: CheckStatus) -> None:
    url = "http://127.0.0.1:8000/v1/models"
    models = FakeLlmEndpointProbe(statuses={url: status})
    choice = ModelChoice("openai/local", "http://127.0.0.1:8000/v1/", "the configuration file")

    report = await _report(models=models, choice=choice)

    assert models.requested == [url]
    assert _line(report, "model").status is check
    assert f"{url} answers HTTP {status}" in _line(report, "model").detail


async def test_another_local_server_that_does_not_answer_is_a_warning() -> None:
    choice = ModelChoice("openai/local", "http://127.0.0.1:8000/v1", "the configuration file")

    report = await _report(models=FakeLlmEndpointProbe(), choice=choice)

    assert _line(report, "model").status is _WARNING
    assert "does not answer" in _line(report, "model").detail


@pytest.mark.parametrize(
    ("model", "api_base", "environ"),
    [
        ("gemini/gemini-2.5-flash", None, {}),
        ("gpt-4o", None, {}),
        ("openai/model", "https://api.example.test/v1", {}),
        ("openai/model", "http://192.0.2.1:8000", {}),
        ("openai/model", "http://127.0.0.1.example.test", {}),
        ("openai/model", "http://127.0.0.1:80@example.test", {}),
        ("ollama/qwen2.5", "http://gpu.example.test:11434", {}),
        ("ollama/qwen2.5", None, {"OLLAMA_API_BASE": "http://192.0.2.1:11434"}),
        ("ollama/qwen2.5", None, {"OLLAMA_API_BASE": "http://[bad"}),
        ("ollama/qwen2.5", None, {"OLLAMA_API_BASE": "gpu:11434"}),
    ],
)
async def test_never_contacts_another_host(
    model: str, api_base: str | None, environ: dict[str, str]
) -> None:
    models = FakeLlmEndpointProbe()
    choice = ModelChoice(model, api_base, "the configuration file")

    report = await _report(models=models, choice=choice, environ=environ)

    assert models.requested == []
    assert "not contacted, the endpoint is not on this host" in _line(report, "model").detail
    assert not report.failed


@pytest.mark.parametrize(
    ("model", "variable"),
    [
        ("anthropic/a", "ANTHROPIC_API_KEY"),
        ("gemini/a", "GEMINI_API_KEY"),
        ("groq/a", "GROQ_API_KEY"),
        ("mistral/a", "MISTRAL_API_KEY"),
        ("openai/a", "OPENAI_API_KEY"),
        ("openrouter/a", "OPENROUTER_API_KEY"),
    ],
)
async def test_says_whether_the_key_of_the_provider_is_set_and_never_its_value(
    model: str, variable: str
) -> None:
    choice = ModelChoice(model, None, "BOMBARDA_MODEL")

    unset = _line(await _report(choice=choice), "model")
    present = _line(await _report(choice=choice, environ={variable: "secret"}), "model")

    assert (unset.status, present.status) == (_WARNING, _OK)
    assert unset.detail.endswith(f"{variable} is not set")
    assert present.detail.endswith(f"{variable} is set")
    assert "secret" not in repr(present)


async def test_suggests_the_recommended_model_of_a_local_ollama_when_none_is_set() -> None:
    models = FakeLlmEndpointProbe({_OLLAMA: ["llama3:8b", "qwen2.5:7b"]})

    report = await _report(models=models, choice=ModelChoice())

    line = _line(report, "model")
    assert (line.status, models.requested) == (_WARNING, [_OLLAMA])
    assert line.detail == f"no model is configured; an Ollama server answers at {_OLLAMA}"
    assert line.advice == (
        'set [llm] model = "ollama/qwen2.5:7b" or BOMBARDA_MODEL; --blind works without one'
    )


async def test_suggests_the_first_model_of_ollama_and_names_the_recommended_one() -> None:
    models = FakeLlmEndpointProbe({_OLLAMA: ["llama3:8b"]})

    report = await _report(models=models, choice=ModelChoice())

    assert '"ollama/llama3:8b"' in _line(report, "model").advice
    assert "recommended: ollama/qwen2.5:7b" in _line(report, "model").advice


async def test_suggests_pulling_a_model_into_an_empty_ollama() -> None:
    report = await _report(models=FakeLlmEndpointProbe({_OLLAMA: []}), choice=ModelChoice())

    assert "ollama pull qwen2.5:7b" in _line(report, "model").advice


async def test_warns_that_a_model_is_needed_when_ollama_does_not_answer() -> None:
    report = await _report(models=FakeLlmEndpointProbe(), choice=ModelChoice())

    line = _line(report, "model")
    assert line.status is _WARNING
    assert "BOMBARDA_MODEL" in line.detail
    assert "--blind works without one" in line.advice


@pytest.mark.parametrize(
    ("host", "url"),
    [
        ("127.0.0.1:12000", "http://127.0.0.1:12000"),
        ("http://localhost", "http://localhost:11434"),
        ("0.0.0.0", _OLLAMA),
        ("0.0.0.0:12000", "http://127.0.0.1:12000"),
        (":12000", "http://127.0.0.1:12000"),
        ("[::1]:12000", "http://[::1]:12000"),
        ("gpu.example.test:11434", _OLLAMA),
        ("127.0.0.1:port", _OLLAMA),
        ("ftp://127.0.0.1", _OLLAMA),
    ],
)
async def test_reads_ollama_host_only_when_it_is_on_this_host(host: str, url: str) -> None:
    models = FakeLlmEndpointProbe()

    await _report(models=models, choice=ModelChoice(), environ={"OLLAMA_HOST": host})

    assert models.requested == [url]


@pytest.mark.parametrize(("emulator", "status"), [(ToolReport(), _WARNING)])
async def test_a_missing_emulator_is_a_warning(emulator: ToolReport, status: CheckStatus) -> None:
    report = await _report(FakeHostDiagnostics(emulator_report=emulator))

    assert (_line(report, "emulator").status, _line(report, "emulator").detail) == (
        status,
        "not found",
    )
    assert not report.failed


async def test_splits_the_message_about_kvm_into_what_is_wrong_and_the_fix() -> None:
    host = FakeHostDiagnostics(acceleration="/dev/kvm is missing: enable virtualization")

    report = await _report(host)

    assert _line(report, "kvm") == CheckResult(
        "kvm", _WARNING, "/dev/kvm is missing", "enable virtualization"
    )


async def test_names_how_to_stop_each_emulator_left_running() -> None:
    left = (
        BombardaEmulator(100, "emulator-5554", "/tmp/bombarda-emulator-a"),
        BombardaEmulator(200, None, "/tmp/bombarda-emulator-b"),
    )

    report = await _report(FakeHostDiagnostics(left_running=left))

    first, second = [result for result in report.results if result.name == "emulators"]
    assert first.detail == "orphan: emulator-5554 (PID 100), log in /tmp/bombarda-emulator-a"
    assert "`adb -s emulator-5554 emu kill`" in first.advice
    assert second.detail.startswith("orphan: an emulator that listens on no port yet (PID 200)")
    assert "`kill 200`" in second.advice
    assert first.advice.startswith("the session that started it is gone")
    assert not report.failed


async def test_a_port_that_fails_is_a_line_and_not_a_crash() -> None:
    class Unreadable(FakeHostDiagnostics):
        async def emulators_left_running(self) -> tuple[BombardaEmulator, ...]:
            raise PortError("the processes could not be read")

    report = await _report(Unreadable())

    assert _line(report, "emulators").detail == "the processes could not be read"
    assert _line(report, "emulators").status is _WARNING


async def test_the_api_base_is_not_in_the_representation_of_the_choice() -> None:
    choice = ModelChoice("openai/a", "http://user:secret@127.0.0.1", "the configuration file")

    assert "secret" not in repr(choice)


async def test_retrace_depends_on_no_particular_finishing_order() -> None:
    host = FakeHostDiagnostics(
        java_report=JavaReport("/j", "11", major=11),
        retrace_report=RetraceReport(),
        delays={"java": 0.02},
    )

    report = await _report(host)

    assert "Java" in _line(report, "retrace").advice


async def test_a_device_that_cannot_be_opened_has_its_line_with_the_advice() -> None:
    host = FakeHostDiagnostics(devices=(), blocked=(AdbDeviceState("SERIAL1", NO_USB_ACCESS),))

    report = await _report(host)

    (line,) = [result for result in report.results if result.name == "device"]
    assert (line.status, line.detail) == (_WARNING, "SERIAL1: no USB access")
    assert "udev rules" in line.advice
    assert not report.failed


async def test_a_device_the_server_names_is_not_reported_twice() -> None:
    host = FakeHostDiagnostics(
        devices=(AdbDeviceState("SERIAL1", "device"),),
        blocked=(AdbDeviceState("SERIAL1", NO_USB_ACCESS),),
    )

    report = await _report(host)

    lines = [result.detail for result in report.results if result.name == "device"]
    assert lines == ["SERIAL1: device"]


async def test_a_device_that_cannot_be_opened_is_seen_without_a_server() -> None:
    host = FakeHostDiagnostics(
        server=AdbServerReport("127.0.0.1:5037", answers=False, local=True),
        blocked=(AdbDeviceState("SERIAL1", NO_USB_ACCESS),),
    )

    report = await _report(host)

    lines = [result.detail for result in report.results if result.name == "device"]
    assert lines == ["SERIAL1: no USB access"]


async def test_a_blocked_device_stays_when_the_server_cannot_list() -> None:
    host = FakeHostDiagnostics(
        listing_failure=PortError("closed"),
        blocked=(AdbDeviceState("SERIAL1", NO_USB_ACCESS),),
    )

    report = await _report(host)

    lines = [result.detail for result in report.results if result.name == "device"]
    assert lines == ["closed", "SERIAL1: no USB access"]


async def test_a_usb_check_that_hangs_says_so_and_keeps_the_devices() -> None:
    host = FakeHostDiagnostics(hanging=frozenset({"usb_devices_without_access"}))

    report = await _report(host, limits=DoctorLimits(check=0.02))

    lines = [result.detail for result in report.results if result.name == "device"]
    assert lines == ["USB access not checked: timed out after 0.02 s", "SERIAL1: device"]
