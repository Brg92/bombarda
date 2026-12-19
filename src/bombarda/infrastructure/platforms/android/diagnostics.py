# SPDX-License-Identifier: Apache-2.0
"""What `doctor` finds on a Linux host with the Android SDK (ADR-0039).

Everything here only reads: no server or emulator is started or stopped. The adb transport is
made only after the server port has been checked, since `adbutils` fails on import on a value
that is not a number (ADR-0036, ADR-0042).
"""

import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import PurePath
from typing import Protocol

from bombarda.domain.diagnostics import (
    AdbDeviceState,
    AdbServerReport,
    BombardaEmulator,
    JavaReport,
    RetraceReport,
    ToolReport,
)
from bombarda.domain.errors import PortError
from bombarda.domain.hosts import is_loopback
from bombarda.domain.ports import HostDiagnostics
from bombarda.infrastructure.platforms.android.detection import parse_device_states
from bombarda.infrastructure.platforms.android.host import (
    console_port,
    is_bombarda_command,
    is_emulator_process,
    log_directory,
    parent_pid,
    parse_listeners,
    socket_inodes,
)
from bombarda.infrastructure.platforms.android.requirements import (
    EmulatorFiles,
    Virtualization,
    acceleration_problem,
    find_emulator,
)
from bombarda.infrastructure.platforms.android.sdk import find_aapt2
from bombarda.infrastructure.platforms.android.server import PORT_VARIABLE, port_problem
from bombarda.infrastructure.platforms.android.transport.emulator import LOG_DIRECTORY_PREFIX
from bombarda.infrastructure.platforms.android.transport.process import run_blocking
from bombarda.infrastructure.platforms.android.transport.tools import ToolRun
from bombarda.infrastructure.platforms.android.usb import (
    DEVICE_NODES,
    SYSFS_DEVICES,
    blocked_devices,
)
from bombarda.infrastructure.platforms.android.versions import (
    newest_first,
    parse_aapt2_version,
    parse_adb_version,
    parse_java_version,
    parse_retrace_version,
)

_HOST_VARIABLE = "ANDROID_ADB_SERVER_HOST"
_RETRACE_CLASS = "com.android.tools.r8.retrace.Retrace"
# What a failed program printed is cut to this, to keep one line.
_FAILURE_LENGTH = 200


class Tools(Protocol):
    """The blocking calls to programs and folders. `ToolTransport` makes them."""

    def which(self, name: str) -> str | None: ...

    def is_file(self, path: str) -> bool: ...

    def is_executable(self, path: str) -> bool: ...

    def list_directory(self, path: str) -> list[str]: ...

    def read_text(self, path: str) -> str: ...

    def denies_access(self, path: str) -> bool: ...

    def run(self, command: Sequence[str], env: Mapping[str, str], timeout: float) -> ToolRun: ...


class Machine(EmulatorFiles, Virtualization, Protocol):
    """The blocking calls about emulators and processes. `EmulatorTransport` makes them."""

    def tcp_table(self) -> str: ...

    def tcp6_table(self) -> str: ...

    def open_files(self, pid: int) -> list[str]: ...

    def process_ids(self) -> list[int]: ...

    def process_name(self, pid: int) -> str: ...

    def process_status(self, pid: int) -> str: ...

    def command_line(self, pid: int) -> list[str]: ...


class AdbListing(Protocol):
    """The blocking calls to the adb server. `AdbTransport` makes them."""

    @property
    def server_host(self) -> str: ...

    @property
    def server_port(self) -> int: ...

    def server_answers(self) -> bool: ...

    def devices_text(self) -> str: ...


@dataclass(frozen=True)
class ToolTimeouts:
    """Seconds a program is given to answer."""

    tool: float = 5.0
    retrace: float = 30.0  # spike S-10


class AndroidDiagnostics(HostDiagnostics):
    def __init__(
        self,
        tools: Tools,
        machine: Machine,
        adb: Callable[[], AdbListing],
        environ: Mapping[str, str],
        *,
        timeouts: ToolTimeouts | None = None,
        usb: tuple[str, str] = (SYSFS_DEVICES, DEVICE_NODES),
    ) -> None:
        """`adb` makes the transport of the server, once the environment allows it."""
        self._tools = tools
        self._machine = machine
        self._make_adb = adb
        self._environ = environ
        self._timeouts = timeouts or ToolTimeouts()
        self._usb = usb

    async def adb(self) -> ToolReport:
        return await run_blocking(self._adb)

    async def adb_server(self) -> AdbServerReport:
        return await asyncio.to_thread(self._adb_server)

    async def adb_devices(self) -> Sequence[AdbDeviceState]:
        return await asyncio.to_thread(self._adb_devices)

    async def usb_devices_without_access(self) -> Sequence[AdbDeviceState]:
        return await asyncio.to_thread(self._usb_devices_without_access)

    async def aapt2(self) -> ToolReport:
        return await run_blocking(self._aapt2)

    async def java(self) -> JavaReport:
        return await run_blocking(self._java)

    async def retrace(self) -> RetraceReport:
        return await run_blocking(self._retrace)

    async def emulator(self) -> ToolReport:
        return ToolReport(await asyncio.to_thread(find_emulator, self._machine, self._environ))

    async def acceleration_problem(self) -> str:
        return await asyncio.to_thread(acceleration_problem, self._machine)

    async def emulators_left_running(self) -> Sequence[BombardaEmulator]:
        return await asyncio.to_thread(self._emulators)

    def _adb(self) -> ToolReport:
        path = self._tools.which("adb")
        if path is None:
            return ToolReport()
        # `adb version` contacts no server and still refuses a bad port, which has its own line.
        environ = {name: value for name, value in self._environ.items() if name != PORT_VARIABLE}
        try:
            run = self._tools.run([path, "version"], environ, self._timeouts.tool)
        except PortError as error:
            return ToolReport(path, problem=str(error))
        version = parse_adb_version(run.stdout) if run.code == 0 else None
        if version is None:
            return ToolReport(path, problem=_failure(run, self._timeouts.tool))
        return ToolReport(path, version)

    def _adb_server(self) -> AdbServerReport:
        if problem := port_problem(self._environ):
            host = self._environ.get(_HOST_VARIABLE) or "127.0.0.1"
            return AdbServerReport(host, answers=False, local=is_loopback(host), problem=problem)
        transport = self._make_adb()
        host, port = transport.server_host, transport.server_port
        answers = transport.server_answers()
        return AdbServerReport(f"{host}:{port}", answers=answers, local=is_loopback(host))

    def _adb_devices(self) -> tuple[AdbDeviceState, ...]:
        if problem := port_problem(self._environ):
            raise PortError(problem)
        return parse_device_states(self._make_adb().devices_text())

    def _usb_devices_without_access(self) -> tuple[AdbDeviceState, ...]:
        # With a server on another host, the USB of this one is not the one in use.
        if not is_loopback(self._environ.get(_HOST_VARIABLE) or "127.0.0.1"):
            return ()
        return blocked_devices(self._tools, *self._usb)

    def _sdk(self) -> str | None:
        return self._environ.get("ANDROID_HOME") or self._environ.get("ANDROID_SDK_ROOT") or None

    def _d8_jar(self) -> str | None:
        """The `d8.jar` of the highest build-tools that has it."""
        sdk = self._sdk()
        if sdk is None:
            return None
        folder = str(PurePath(sdk, "build-tools"))
        for version in newest_first(self._tools.list_directory(folder)):
            path = str(PurePath(folder, version, "lib", "d8.jar"))
            if self._tools.is_file(path):
                return path
        return None

    def _aapt2(self) -> ToolReport:
        path = find_aapt2(self._environ, self._tools)
        if path is None:
            return ToolReport()
        try:
            run = self._tools.run([path, "version"], self._environ, self._timeouts.tool)
        except PortError as error:
            return ToolReport(path, problem=str(error))
        # It answers on stderr.
        version = parse_aapt2_version(run.stdout + run.stderr) if run.code == 0 else None
        if version is None:
            return ToolReport(path, problem=_failure(run, self._timeouts.tool))
        return ToolReport(path, version)

    def _java_path(self) -> tuple[str | None, str]:
        """The Java the SDK launchers would run, and why it cannot be run (spike S-10)."""
        if home := self._environ.get("JAVA_HOME"):
            path = str(PurePath(home, "bin", "java"))
            if self._tools.is_executable(path):
                return path, ""
            # The launchers do not fall back to `PATH`.
            return path, "JAVA_HOME has no bin/java that can be run"
        return self._tools.which("java"), ""

    def _java(self) -> JavaReport:
        path, problem = self._java_path()
        if path is None or problem:
            return JavaReport(path, problem=problem)
        try:
            run = self._tools.run([path, "-version"], self._environ, self._timeouts.tool)
        except PortError as error:
            return JavaReport(path, problem=str(error))
        parsed = parse_java_version(run.stderr) if run.code == 0 else None
        if parsed is None:
            return JavaReport(path, problem=_failure(run, self._timeouts.tool))
        version, major = parsed
        return JavaReport(path, version, major=major)

    def _launcher(self) -> str | None:
        if sdk := self._sdk():
            folder = str(PurePath(sdk, "cmdline-tools"))
            versions = newest_first(self._tools.list_directory(folder))
            for version in ("latest", *versions):
                path = str(PurePath(folder, version, "bin", "retrace"))
                if self._tools.is_executable(path):
                    return path
        return self._tools.which("retrace")

    def _retrace(self) -> RetraceReport:
        if launcher := self._launcher():
            return self._try_retrace(launcher, [launcher], fallback=False)
        jar = self._d8_jar()
        java, problem = self._java_path()
        if jar is None or java is None or problem:
            return RetraceReport()
        return self._try_retrace(jar, [java, "-cp", jar, _RETRACE_CLASS], fallback=True)

    def _try_retrace(self, path: str, command: list[str], *, fallback: bool) -> RetraceReport:
        timeout = self._timeouts.retrace
        try:
            run = self._tools.run([*command, "--version"], self._environ, timeout)
        except PortError as error:
            return RetraceReport(path, problem=str(error), fallback=fallback)
        version = parse_retrace_version(run.stdout) if run.code == 0 else None
        if version is None:
            return RetraceReport(path, problem=_failure(run, timeout), fallback=fallback)
        return RetraceReport(path, version, fallback=fallback)

    def _emulators(self) -> tuple[BombardaEmulator, ...]:
        # One for each log directory: the process with a console port, else the first.
        found: dict[str, tuple[int, int | None]] = {}
        in_use: set[str] = set()
        try:
            listeners = parse_listeners(self._machine.tcp_table(), self._machine.tcp6_table())
            for pid in sorted(self._machine.process_ids()):
                if not is_emulator_process(self._machine.process_name(pid)):
                    continue
                files = self._machine.open_files(pid)
                directory = log_directory(files, LOG_DIRECTORY_PREFIX)
                if directory is None:
                    continue
                if self._launcher_runs(pid):
                    in_use.add(directory)
                port = console_port(listeners, socket_inodes(files))
                if directory not in found or (found[directory][1] is None and port is not None):
                    found[directory] = (pid, port)
        except OSError as error:
            raise PortError(f"the processes could not be read: {error}") from error
        return tuple(
            BombardaEmulator(pid, None if port is None else f"emulator-{port}", directory)
            for directory, (pid, port) in sorted(found.items(), key=lambda item: item[1][0])
            if directory not in in_use
        )

    def _launcher_runs(self, pid: int) -> bool:
        """Whether the Bombarda that started an emulator is still its parent.

        An orphan is given to PID 1 or to a subreaper, so its parent is something else.
        """
        parent = parent_pid(self._machine.process_status(pid))
        while parent and is_emulator_process(self._machine.process_name(parent)):
            parent = parent_pid(self._machine.process_status(parent))
        return parent is not None and is_bombarda_command(self._machine.command_line(parent))


def _failure(run: ToolRun, timeout: float) -> str:
    """Why a program gave no version, on one line."""
    if run.code is None:
        return f"timed out after {timeout:g} s"
    lines = (line.strip() for line in f"{run.stdout}\n{run.stderr}".splitlines())
    said = " ".join(line for line in lines if line)
    if len(said) > _FAILURE_LENGTH:
        said = f"{said[:_FAILURE_LENGTH]}..."
    return f"exit code {run.code}: {said}" if said else f"exit code {run.code}, no output"
