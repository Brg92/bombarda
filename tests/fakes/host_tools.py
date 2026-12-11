# SPDX-License-Identifier: Apache-2.0
"""The programs, folders and processes of a host, without any: the two transports of
`AndroidDiagnostics` that are not adb.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from bombarda.domain.errors import PortError
from bombarda.infrastructure.platforms.android.transport.tools import ToolRun

SDK = "/sdk"
ADB = f"{SDK}/platform-tools/adb"
AAPT2 = f"{SDK}/build-tools/36.1.0/aapt2"
D8 = f"{SDK}/build-tools/36.1.0/lib/d8.jar"
JAVA = "/jdk/bin/java"
LAUNCHER = f"{SDK}/cmdline-tools/latest/bin/retrace"
EMULATOR = f"{SDK}/emulator/emulator"

JAVA_21 = ToolRun(0, "", 'openjdk version "21.0.8" 2025-07-15\n')
ANSWERS = {
    (ADB, "version"): ToolRun(0, "Android Debug Bridge version 1.0.41\nVersion 37.0.3-1\n", ""),
    (AAPT2, "version"): ToolRun(0, "", "Android Asset Packaging Tool (aapt) 2.20-14042983\n"),
    (JAVA, "-version"): JAVA_21,
    (LAUNCHER, "--version"): ToolRun(0, "Retrace 9.6.0 (build x)\n", ""),
    (JAVA, "-cp", D8, "com.android.tools.r8.retrace.Retrace", "--version"): ToolRun(
        0, "Retrace 9.0.3-dev (build y)\n", ""
    ),
}


@dataclass
class FakeTools:
    """Files that exist, and what the programs among them answer."""

    files: set[str] = field(
        default_factory=lambda: {ADB, AAPT2, D8, JAVA, LAUNCHER, EMULATOR},
    )
    on_path: dict[str, str] = field(default_factory=lambda: {"adb": ADB, "java": JAVA})
    answers: dict[tuple[str, ...], ToolRun] = field(default_factory=lambda: dict(ANSWERS))
    # Programs that cannot be started.
    broken: set[str] = field(default_factory=set[str])

    def __post_init__(self) -> None:
        self.runs: list[tuple[tuple[str, ...], Mapping[str, str], float]] = []

    def which(self, name: str) -> str | None:
        return self.on_path.get(name)

    def is_file(self, path: str) -> bool:
        return path in self.files

    def is_executable(self, path: str) -> bool:
        return path in self.files

    def read_text(self, path: str) -> str:
        return ""

    def denies_access(self, path: str) -> bool:
        return False

    def list_directory(self, path: str) -> list[str]:
        parts = len(PurePosixPath(path).parts)
        names = {
            PurePosixPath(file).parts[parts] for file in self.files if file.startswith(f"{path}/")
        }
        return sorted(names)

    def run(self, command: Sequence[str], env: Mapping[str, str], timeout: float) -> ToolRun:
        if command[0] in self.broken:
            raise PortError(f"{command[0]} could not be run")
        self.runs.append((tuple(command), env, timeout))
        return self.answers[tuple(command)]


@dataclass
class FakeProcessEntry:
    name: str
    files: list[str] = field(default_factory=list[str])
    parent: int = 0
    command: list[str] = field(default_factory=list[str])


@dataclass
class FakeMachine:
    """The processes and sockets of the host, and its `/dev/kvm`."""

    processes: dict[int, FakeProcessEntry] = field(default_factory=dict[int, FakeProcessEntry])
    # The sockets listening on each port of 127.0.0.1.
    listening: dict[int, int] = field(default_factory=dict[int, int])
    kvm: bool = True
    kvm_writable: bool = True
    executables: set[str] = field(default_factory=lambda: {EMULATOR})
    on_path: str | None = None
    unreadable: bool = False

    def which_emulator(self) -> str | None:
        return self.on_path

    def is_executable(self, path: str) -> bool:
        return path in self.executables

    def kvm_exists(self) -> bool:
        return self.kvm

    def kvm_accessible(self) -> bool:
        return self.kvm_writable

    def tcp_table(self) -> str:
        if self.unreadable:
            raise PermissionError("/proc/net/tcp")
        rows = ["  sl  local_address rem_address   st tx_queue rx_queue tr tm->when ... inode"]
        rows += [
            f"   0: 0100007F:{port:04X} 00000000:0000 0A 0:0 00:0 0 1000 0 {inode} 1"
            for port, inode in self.listening.items()
        ]
        return "\n".join(rows) + "\n"

    def open_files(self, pid: int) -> list[str]:
        return list(self.processes[pid].files)

    def process_ids(self) -> list[int]:
        return list(self.processes)

    def process_name(self, pid: int) -> str:
        return self.processes[pid].name if pid in self.processes else ""

    def process_status(self, pid: int) -> str:
        if pid not in self.processes:
            return ""
        return f"Name:\t{self.processes[pid].name}\nPPid:\t{self.processes[pid].parent}\n"

    def command_line(self, pid: int) -> list[str]:
        return list(self.processes[pid].command) if pid in self.processes else []
