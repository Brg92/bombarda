# SPDX-License-Identifier: Apache-2.0
"""A host that emulators can be started on, without processes: the two transports of
`AndroidEmulatorLauncher`. Time passes only when the launcher sleeps.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.infrastructure.platforms.android.transport.adb import ListedDevice
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport, getprop

SDK = "/sdk"
BINARY = f"{SDK}/emulator/emulator"
BOOTED = getprop(
    sys__boot_completed="1",
    ro__kernel__qemu="1",
    ro__build__version__sdk="36",
    ro__product__model="sdk_gphone64_x86_64",
)
BOOTING = getprop(ro__kernel__qemu="1")


@dataclass
class Behaviour:
    """How the emulators of a test turn out."""

    device_after: float = 2.0  # seconds until adb reports `device`
    boot_after: float = 4.0  # seconds until `sys.boot_completed`
    exits_after: float | None = None
    exit_code: int = 1
    obeys_emu_kill: bool = True
    emu_kill_fails: bool = False
    obeys_terminate: bool = True
    log: str | None = None  # the tail of the log, instead of the numbered lines


class FakeProcess:
    def __init__(self, host: "FakeEmulatorHost", pid: int, port: int) -> None:
        self.pid = pid
        self.port = port
        self.terminated = False
        self.killed = False
        self.code: int | None = None
        self._host = host
        self._started = host.now
        self.exits_after = host.behaviour.exits_after
        # A taken port stays with its holder, and the emulator runs on without it.
        self.listens = not host.holds(port) and not host.holds(port + 1)

    @property
    def age(self) -> float:
        return self._host.now - self._started

    def poll(self) -> int | None:
        if self.code is None and self.exits_after is not None and self.age >= self.exits_after:
            self.code = self._host.behaviour.exit_code
        return self.code

    def terminate(self) -> None:
        self.terminated = True
        if self._host.behaviour.obeys_terminate:
            self.code = 0

    def kill(self) -> None:
        self.killed = True
        self.code = -9

    def wait(self, timeout: float) -> int | None:
        return self.poll()


@dataclass
class FakeEmulatorHost:
    behaviour: Behaviour = field(default_factory=Behaviour)
    avds: str = "Pixel_API_36\n"
    executables: tuple[str, ...] = (BINARY,)
    on_path: str | None = None
    kvm: bool = True
    kvm_writable: bool = True
    launch_failure: PortError | None = None
    # Ports another process listens on.
    busy: set[int] = field(default_factory=set[int])
    # Ports another process takes between the check and the launch.
    raced: set[int] = field(default_factory=set[int])
    # Overrides `Behaviour.exits_after` for the first emulator only.
    first_exits_after: float | None = None

    def __post_init__(self) -> None:
        self.now = 0.0
        self.processes: list[FakeProcess] = []
        self.commands: list[list[str]] = []
        self.emu_kills: list[str] = []
        self.directories: list[Path] = []
        self.removed: list[Path] = []

    def clock(self) -> float:
        return self.now

    async def sleep(self, seconds: float) -> None:
        self.now += seconds

    def holds(self, port: int) -> bool:
        return port in self.busy

    def which_emulator(self) -> str | None:
        return self.on_path

    def is_executable(self, path: str) -> bool:
        return path in self.executables

    def list_avds(self, emulator: str) -> str:
        return self.avds

    def kvm_exists(self) -> bool:
        return self.kvm

    def kvm_accessible(self) -> bool:
        return self.kvm_writable

    def port_is_free(self, port: int) -> bool:
        listening = {n for p in self._alive() if p.listens for n in (p.port, p.port + 1)}
        return port not in self.busy and port not in listening

    def tcp_table(self) -> str:
        rows = ["  sl  local_address rem_address   st tx_queue rx_queue tr tm->when ... inode"]
        owners = [(port, 9000 + port) for port in sorted(self.busy)]
        owners += [
            (port, process.pid * 10 + offset)
            for process in self._alive()
            if process.listens
            for offset, port in enumerate((process.port, process.port + 1))
        ]
        for port, inode in owners:
            rows.append(f"   0: 0100007F:{port:04X} 00000000:0000 0A 0:0 00:0 0 1000 0 {inode} 1")
        return "\n".join(rows) + "\n"

    def open_files(self, pid: int) -> list[str]:
        for process in self._alive():
            if process.pid == pid and process.listens:
                return ["/dev/null", f"socket:[{pid * 10}]", f"socket:[{pid * 10 + 1}]"]
        return []

    def new_log_directory(self) -> Path:
        directory = Path(f"/logs/{len(self.directories)}")
        self.directories.append(directory)
        return directory

    def remove_directory(self, directory: Path) -> None:
        self.removed.append(directory)

    def launch(self, command: Sequence[str], log: Path) -> FakeProcess:
        if self.launch_failure is not None:
            raise self.launch_failure
        self.commands.append(list(command))
        port = int(command[command.index("-port") + 1])
        if port in self.raced:
            self.busy.add(port)
        process = FakeProcess(self, 100 + len(self.processes), port)
        if not self.processes and self.first_exits_after is not None:
            process.exits_after = self.first_exits_after
        self.processes.append(process)
        return process

    def read_tail(self, path: Path, size: int) -> str:
        if self.behaviour.log is not None:
            return self.behaviour.log
        return "".join(f"line {number}\n" for number in range(40)) + "ERROR | it broke\n"

    def kill_emulator(self, adb: str, server_port: int, serial: str) -> None:
        self.emu_kills.append(serial)
        if self.behaviour.emu_kill_fails:
            raise PortError("emu kill failed")
        for process in self._alive():
            if serial == f"emulator-{process.port}" and self.behaviour.obeys_emu_kill:
                process.code = 0

    def _alive(self) -> list[FakeProcess]:
        return [process for process in self.processes if process.poll() is None]


class FakeEmulatorAdb(FakeAdbTransport):
    """The adb server of the host: it lists the emulators that run and `connected` devices."""

    def __init__(
        self,
        host: FakeEmulatorHost,
        *connected: FakeAdbDevice,
        server_host: str = "127.0.0.1",
        adb: str | None = "/usr/bin/adb",
        answers: bool = True,
    ) -> None:
        super().__init__(*connected, host=server_host, adb=adb, answers=answers)
        self._host = host
        self._connected = connected

    def list_devices(self) -> Sequence[ListedDevice]:
        emulators = [
            ListedDevice(
                f"emulator-{process.port}",
                "device" if process.age >= self._host.behaviour.device_after else "offline",
            )
            for process in self._host.processes
            if process.poll() is None
        ]
        return [*super().list_devices(), *emulators]

    def getprop(self, serial: str) -> str:
        for process in self._host.processes:
            if process.poll() is None and serial == f"emulator-{process.port}":
                booted = process.age >= self._host.behaviour.boot_after
                return BOOTED if booted else BOOTING
        raise DeviceUnavailable(f"device '{serial}' not found")

    def root_probe(self, serial: str) -> str:
        return "2000"
