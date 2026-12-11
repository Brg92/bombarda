# SPDX-License-Identifier: Apache-2.0
"""How `AndroidDiagnostics` finds the tools, the server and the emulators (ADR-0038)."""

from dataclasses import replace

import pytest

from bombarda.domain.diagnostics import (
    AdbDeviceState,
    AdbServerReport,
    BombardaEmulator,
    JavaReport,
    RetraceReport,
    ToolReport,
)
from bombarda.domain.errors import PortError
from bombarda.infrastructure.platforms.android.diagnostics import (
    AndroidDiagnostics,
    ToolTimeouts,
)
from bombarda.infrastructure.platforms.android.host import LOG_NAME
from bombarda.infrastructure.platforms.android.transport.emulator import EmulatorTransport
from bombarda.infrastructure.platforms.android.transport.tools import ToolRun
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport
from tests.fakes.host_tools import (
    AAPT2,
    ADB,
    ANSWERS,
    D8,
    EMULATOR,
    JAVA,
    LAUNCHER,
    SDK,
    FakeMachine,
    FakeProcessEntry,
    FakeTools,
)

pytestmark = pytest.mark.asyncio

_LOG = "/tmp/bombarda-emulator-abc/emulator.log"


def _diagnostics(
    tools: FakeTools | None = None,
    machine: FakeMachine | None = None,
    adb: FakeAdbTransport | None = None,
    environ: dict[str, str] | None = None,
    **extra: str,
) -> AndroidDiagnostics:
    server = adb or FakeAdbTransport(FakeAdbDevice("SERIAL1"))
    return AndroidDiagnostics(
        tools or FakeTools(),
        machine or FakeMachine(),
        lambda: server,
        ({"ANDROID_HOME": SDK} if environ is None else environ) | extra,
    )


def _no_transport() -> FakeAdbTransport:
    raise AssertionError("the transport was made although the port is not valid")


async def test_reads_the_version_of_the_adb_on_path() -> None:
    assert await _diagnostics().adb() == ToolReport(ADB, "1.0.41 (37.0.3)")


async def test_reports_a_missing_adb() -> None:
    assert await _diagnostics(FakeTools(on_path={})).adb() == ToolReport()


async def test_asks_adb_its_version_without_the_server_port() -> None:
    tools = FakeTools()

    await _diagnostics(tools, ANDROID_ADB_SERVER_PORT="99999", HOME="/home/user").adb()

    ((command, env, timeout),) = tools.runs
    assert command == (ADB, "version")
    assert dict(env) == {"ANDROID_HOME": SDK, "HOME": "/home/user"}
    assert timeout == ToolTimeouts().tool


@pytest.mark.parametrize(
    ("run", "problem"),
    [
        (ToolRun(None, "", ""), "timed out after 5 s"),
        (
            ToolRun(1, "", "cannot execute\n\nbinary file\n"),
            "exit code 1: cannot execute binary file",
        ),
        (ToolRun(126, "", ""), "exit code 126, no output"),
        (ToolRun(0, "something else", ""), "exit code 0: something else"),
        (ToolRun(1, "x" * 500, ""), f"exit code 1: {'x' * 200}..."),
    ],
)
async def test_says_why_a_program_gives_no_version(run: ToolRun, problem: str) -> None:
    tools = FakeTools(answers=ANSWERS | {(ADB, "version"): run})

    assert await _diagnostics(tools).adb() == ToolReport(ADB, problem=problem)


@pytest.mark.parametrize("method", ["adb", "aapt2", "java", "retrace"])
async def test_a_program_that_cannot_be_started_is_reported(method: str) -> None:
    tools = FakeTools(broken={ADB, AAPT2, JAVA, LAUNCHER})

    report: ToolReport = await getattr(_diagnostics(tools), method)()

    assert report.path
    assert report.version is None
    assert "could not be run" in report.problem


@pytest.mark.parametrize("method", ["aapt2", "java", "retrace"])
async def test_a_program_that_fails_is_reported(method: str) -> None:
    tools = FakeTools(answers={command: ToolRun(1, "broken", "") for command in ANSWERS})

    report: ToolReport = await getattr(_diagnostics(tools), method)()

    assert report.version is None
    assert report.problem == "exit code 1: broken"


async def test_says_where_the_server_answers() -> None:
    server = await _diagnostics().adb_server()

    assert server == AdbServerReport("127.0.0.1:5037", answers=True, local=True)


async def test_says_that_a_remote_server_does_not_answer() -> None:
    adb = FakeAdbTransport(answers=False, host="adb.example.test")

    server = await _diagnostics(adb=adb).adb_server()

    assert server == AdbServerReport("adb.example.test:5037", answers=False, local=False)
    assert adb.started_with == []


@pytest.mark.parametrize("port", ["99999", "65536", "0", "-1", "abc", ""])
async def test_a_bad_server_port_is_data_and_makes_no_transport(port: str) -> None:
    diagnostics = AndroidDiagnostics(
        FakeTools(), FakeMachine(), _no_transport, {"ANDROID_ADB_SERVER_PORT": port}
    )

    server = await diagnostics.adb_server()

    assert not server.answers
    assert server.local
    assert server.problem == f"ANDROID_ADB_SERVER_PORT is not a port number: {port!r}"
    with pytest.raises(PortError, match="not a port number"):
        await diagnostics.adb_devices()


@pytest.mark.parametrize("port", ["1", "5037", "65535"])
async def test_accepts_a_port_in_range(port: str) -> None:
    server = await _diagnostics(ANDROID_ADB_SERVER_PORT=port).adb_server()

    assert not server.problem


async def test_lists_every_device_with_its_state() -> None:
    adb = FakeAdbTransport(
        FakeAdbDevice("SERIAL1"), FakeAdbDevice("????", state="no permissions (udev)")
    )

    assert await _diagnostics(adb=adb).adb_devices() == (
        AdbDeviceState("SERIAL1", "device"),
        AdbDeviceState("????", "no permissions (udev)"),
    )


async def test_takes_aapt2_of_the_highest_build_tools_that_has_it() -> None:
    older = f"{SDK}/build-tools/9.0.0/aapt2"
    tools = FakeTools(files={older, AAPT2, f"{SDK}/build-tools/37.0.0/other"})

    assert await _diagnostics(tools).aapt2() == ToolReport(AAPT2, "2.20-14042983")


@pytest.mark.parametrize(
    "environ", [{"ANDROID_SDK_ROOT": SDK}, {"ANDROID_HOME": "", "ANDROID_SDK_ROOT": SDK}]
)
async def test_reads_the_sdk_root_when_android_home_is_not_set(environ: dict[str, str]) -> None:
    assert (await _diagnostics(environ=environ).aapt2()).path == AAPT2


async def test_takes_aapt2_on_path_without_an_sdk() -> None:
    tools = FakeTools(
        on_path={"aapt2": "/usr/bin/aapt2"},
        answers={("/usr/bin/aapt2", "version"): ANSWERS[(AAPT2, "version")]},
    )

    assert (await _diagnostics(tools, environ={}).aapt2()).path == "/usr/bin/aapt2"
    assert await _diagnostics(FakeTools(on_path={}), environ={}).aapt2() == ToolReport()


async def test_runs_the_java_of_java_home_before_the_one_on_path() -> None:
    java = "/other/bin/java"
    tools = FakeTools(files={java}, answers={(java, "-version"): ANSWERS[(JAVA, "-version")]})

    report = await _diagnostics(tools, JAVA_HOME="/other").java()

    assert report == JavaReport(java, "21.0.8", major=21)


async def test_does_not_fall_back_to_path_from_a_bad_java_home() -> None:
    tools = FakeTools()

    report = await _diagnostics(tools, JAVA_HOME="/nonexistent").java()

    assert report == JavaReport(
        "/nonexistent/bin/java", problem="JAVA_HOME has no bin/java that can be run"
    )
    assert tools.runs == []


async def test_takes_the_java_on_path_with_an_empty_java_home() -> None:
    assert (await _diagnostics(JAVA_HOME="").java()).path == JAVA
    assert await _diagnostics(FakeTools(on_path={})).java() == JavaReport()


async def test_checks_the_launcher_with_the_whole_environment() -> None:
    tools = FakeTools()

    report = await _diagnostics(tools, SKIP_JDK_VERSION_CHECK="1").retrace()

    assert report == RetraceReport(LAUNCHER, "9.6.0")
    ((command, env, timeout),) = tools.runs
    assert command == (LAUNCHER, "--version")
    assert env["SKIP_JDK_VERSION_CHECK"] == "1"
    assert timeout == 30.0


async def test_takes_the_launcher_of_latest_then_of_the_highest_version_then_of_path() -> None:
    old = f"{SDK}/cmdline-tools/9.0/bin/retrace"
    new = f"{SDK}/cmdline-tools/11.0/bin/retrace"
    on_path = "/opt/bin/retrace"
    answer = ANSWERS[(LAUNCHER, "--version")]
    answers = {(path, "--version"): answer for path in (LAUNCHER, old, new, on_path)}

    async def chosen(files: set[str]) -> str | None:
        tools = FakeTools(files=files, on_path={"retrace": on_path}, answers=answers)
        return (await _diagnostics(tools).retrace()).path

    assert await chosen({old, new, LAUNCHER}) == LAUNCHER
    assert await chosen({old, new}) == new
    assert await chosen(set()) == on_path


async def test_falls_back_to_the_class_in_d8_without_a_launcher() -> None:
    tools = FakeTools(files={JAVA, D8})

    report = await _diagnostics(tools).retrace()

    assert report == RetraceReport(D8, "9.0.3-dev", fallback=True)


@pytest.mark.parametrize(
    "tools",
    [
        FakeTools(files={JAVA}),  # no jar
        FakeTools(files={D8}, on_path={}),  # no java
    ],
)
async def test_finds_no_retrace_without_a_launcher_or_a_usable_fallback(tools: FakeTools) -> None:
    assert await _diagnostics(tools).retrace() == RetraceReport()


async def test_finds_no_fallback_with_a_bad_java_home() -> None:
    tools = FakeTools(files={JAVA, D8})

    assert await _diagnostics(tools, JAVA_HOME="/nonexistent").retrace() == RetraceReport()


async def test_finds_the_emulator_as_the_launcher_does_and_does_not_run_it() -> None:
    tools = FakeTools()

    assert await _diagnostics(tools).emulator() == ToolReport(EMULATOR)
    assert await _diagnostics(tools, FakeMachine(executables=set())).emulator() == ToolReport()
    assert tools.runs == []


async def test_says_why_acceleration_cannot_be_used() -> None:
    async def problem(machine: FakeMachine) -> str:
        return await _diagnostics(machine=machine).acceleration_problem()

    assert await problem(FakeMachine()) == ""
    assert "/dev/kvm is missing" in await problem(FakeMachine(kvm=False))
    assert "`kvm` group" in await problem(FakeMachine(kvm_writable=False))


def _machine(*processes: FakeProcessEntry, listening: dict[int, int] | None = None) -> FakeMachine:
    entries = {100 + position: process for position, process in enumerate(processes)}
    return FakeMachine(entries, listening or {})


def _emulator_process(*inodes: int, log: str = _LOG) -> FakeProcessEntry:
    return FakeProcessEntry(
        "qemu-system-x86", ["/dev/null", log, *(f"socket:[{inode}]" for inode in inodes)]
    )


async def test_finds_a_running_emulator_by_its_log_and_ports() -> None:
    machine = _machine(_emulator_process(7, 8, 9), listening={5556: 7, 5557: 8, 8554: 9})

    (emulator,) = await _diagnostics(machine=machine).emulators_left_running()

    assert emulator == BombardaEmulator(100, "emulator-5556", "/tmp/bombarda-emulator-abc")


async def test_finds_one_whose_log_was_removed() -> None:
    machine = _machine(_emulator_process(log=f"{_LOG} (deleted)"))

    (emulator,) = await _diagnostics(machine=machine).emulators_left_running()

    assert emulator.log_directory == "/tmp/bombarda-emulator-abc"
    assert emulator.serial is None


async def test_reports_each_emulator_once_with_the_process_that_has_the_console() -> None:
    other = "/tmp/bombarda-emulator-xyz/emulator.log"
    machine = _machine(
        FakeProcessEntry("emulator", [_LOG]),  # a helper that kept the log
        _emulator_process(7, 8),
        _emulator_process(9, log=other),
        FakeProcessEntry("qemu-system-x86", [other]),
        listening={5554: 7, 5555: 8, 5558: 9},
    )

    found = await _diagnostics(machine=machine).emulators_left_running()

    assert [(emulator.pid, emulator.serial) for emulator in found] == [
        (101, "emulator-5554"),
        (102, "emulator-5558"),
    ]


@pytest.mark.parametrize(
    "command",
    [
        ["/venv/bin/python3", "/venv/bin/bombarda", "run"],
        ["/venv/bin/python3.11", "-I", "/venv/bin/bombarda"],
        ["python", "-m", "bombarda", "run"],
        ["/usr/bin/bombarda"],
    ],
)
async def test_leaves_alone_the_emulator_of_a_running_session(command: list[str]) -> None:
    session = FakeProcessEntry("bombarda", command=command)
    emulator = replace(_emulator_process(7), parent=100)
    helper = FakeProcessEntry("emulator", [_LOG], parent=101)
    machine = _machine(session, emulator, helper, listening={5554: 7})

    assert await _diagnostics(machine=machine).emulators_left_running() == ()


async def test_finds_the_session_above_an_emulator_launcher_that_stayed() -> None:
    session = FakeProcessEntry("bombarda", command=["/venv/bin/bombarda"])
    launcher = FakeProcessEntry("emulator", parent=100)
    machine = _machine(session, launcher, replace(_emulator_process(), parent=101))

    assert await _diagnostics(machine=machine).emulators_left_running() == ()


@pytest.mark.parametrize(
    "command",
    [
        ["/sbin/init"],
        ["/usr/lib/systemd/systemd", "--user"],
        ["python3", "/home/bombarda/work/script.py", "bombarda"],
        ["python3", "-m", "pytest", "bombarda"],
        ["python3"],
        [],
    ],
)
async def test_reports_an_emulator_given_to_another_parent(command: list[str]) -> None:
    parent = FakeProcessEntry("systemd", command=command)
    machine = _machine(parent, replace(_emulator_process(), parent=100))

    (emulator,) = await _diagnostics(machine=machine).emulators_left_running()

    assert emulator.pid == 101


async def test_leaves_alone_what_bombarda_did_not_start() -> None:
    machine = _machine(
        FakeProcessEntry("netsimd", [_LOG]),
        FakeProcessEntry("qemu-system-x86", ["/home/user/emulator.log"]),
        FakeProcessEntry("qemu-system-x86", ["/tmp/bombarda-emulator-abc/other.log"]),
    )

    assert await _diagnostics(machine=machine).emulators_left_running() == ()


async def test_a_host_that_cannot_be_read_is_a_port_error() -> None:
    with pytest.raises(PortError, match="could not be read"):
        await _diagnostics(machine=FakeMachine(unreadable=True)).emulators_left_running()


async def test_looks_for_the_log_where_the_launcher_writes_it() -> None:
    directory = EmulatorTransport().new_log_directory()
    try:
        machine = _machine(_emulator_process(log=str(directory / LOG_NAME)))

        (emulator,) = await _diagnostics(machine=machine).emulators_left_running()
    finally:
        directory.rmdir()

    assert emulator.log_directory == str(directory)


async def test_takes_the_timeouts_it_is_given() -> None:
    tools = FakeTools()
    diagnostics = AndroidDiagnostics(
        tools,
        FakeMachine(),
        FakeAdbTransport,
        {"ANDROID_HOME": SDK},
        timeouts=replace(ToolTimeouts(), tool=1.0, retrace=2.0),
    )

    await diagnostics.java()
    await diagnostics.retrace()

    assert [timeout for *_, timeout in tools.runs] == [1.0, 2.0]
