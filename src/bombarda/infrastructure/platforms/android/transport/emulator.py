# SPDX-License-Identifier: Apache-2.0
"""Thin wrappers around the emulator and the host: no parsing and no decisions (ADR-0019,
ADR-0035). Every method blocks. The helper programs (`-list-avds`, `adb emu kill`) are run by
`process.run_program`, which ends them when their time is up or the session is cancelled
(ADR-0053). `launch` is not one of them: the emulator is stopped by its own bounded stop.
"""

import contextlib
import errno
import os
import shutil
import socket
import subprocess
import tempfile
from collections.abc import Sequence
from pathlib import Path

from bombarda.domain.errors import PortError
from bombarda.infrastructure.platforms.android.transport.process import run_program

_LIST_TIMEOUT_SECONDS = 30.0
_KILL_TIMEOUT_SECONDS = 20.0
# The temporary directory of each emulator Bombarda starts begins with this.
LOG_DIRECTORY_PREFIX = "bombarda-emulator-"
# The host has no IPv6, or no IPv6 loopback.
_NO_IPV6 = (errno.EAFNOSUPPORT, errno.EADDRNOTAVAIL)


class EmulatorProcess:
    """One emulator started by `EmulatorTransport.launch`."""

    def __init__(self, process: "subprocess.Popen[bytes]") -> None:
        self._process = process

    @property
    def pid(self) -> int:
        return self._process.pid

    def poll(self) -> int | None:
        return self._process.poll()

    def terminate(self) -> None:
        self._process.terminate()

    def kill(self) -> None:
        self._process.kill()

    def wait(self, timeout: float) -> int | None:
        """The exit code, or `None` if the process is still running after `timeout` seconds."""
        try:
            return self._process.wait(timeout)
        except subprocess.TimeoutExpired:
            return None


class EmulatorTransport:
    """The calls Bombarda makes to start and stop an emulator."""

    def __init__(self, kvm: Path = Path("/dev/kvm")) -> None:
        self._kvm = kvm

    def which_emulator(self) -> str | None:
        """The `emulator` on `PATH`, with symbolic links resolved."""
        found = shutil.which("emulator")
        return None if found is None else os.path.realpath(found)

    def is_executable(self, path: str) -> bool:
        return Path(path).is_file() and os.access(path, os.X_OK)

    def list_avds(self, emulator: str) -> str:
        command = [emulator, "-list-avds"]
        try:
            run = run_program(command, timeout=_LIST_TIMEOUT_SECONDS)
            run.check(command, _LIST_TIMEOUT_SECONDS)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise PortError(f"the AVDs could not be listed: {error}") from error
        return run.stdout.decode(errors="replace")

    def kvm_exists(self) -> bool:
        return self._kvm.exists()

    def kvm_accessible(self) -> bool:
        return os.access(self._kvm, os.R_OK | os.W_OK)

    def port_is_free(self, port: int) -> bool:
        """Whether nothing listens on the port, on either loopback address."""
        for family, address in ((socket.AF_INET, "127.0.0.1"), (socket.AF_INET6, "::1")):
            try:
                with socket.socket(family, socket.SOCK_STREAM) as probe:
                    # A connection that is closing does not make the port busy.
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                    probe.bind((address, port))
            except OSError as error:
                if family is socket.AF_INET6 and error.errno in _NO_IPV6:
                    continue
                return False
        return True

    def tcp_table(self) -> str:
        """The IPv4 TCP sockets of this host, as the kernel lists them."""
        return Path("/proc/net/tcp").read_text(encoding="ascii")

    def tcp6_table(self) -> str:
        """The IPv6 TCP sockets; empty when the host has no IPv6, which removes the file."""
        try:
            return Path("/proc/net/tcp6").read_text(encoding="ascii")
        except FileNotFoundError:
            return ""

    def open_files(self, pid: int) -> list[str]:
        """What the descriptors of a process point to; empty once it is gone."""
        targets: list[str] = []
        with contextlib.suppress(OSError):
            for descriptor in Path(f"/proc/{pid}/fd").iterdir():
                with contextlib.suppress(OSError):  # closed while it was being read
                    targets.append(str(descriptor.readlink()))
        return targets

    def process_ids(self) -> list[int]:
        return [int(entry.name) for entry in Path("/proc").iterdir() if entry.name.isdigit()]

    def process_name(self, pid: int) -> str:
        """The name the kernel holds, cut at 15 characters; empty once the process is gone."""
        try:
            return Path(f"/proc/{pid}/comm").read_text(errors="replace").strip()
        except OSError:
            return ""

    def process_status(self, pid: int) -> str:
        """`/proc/<pid>/status`; empty once the process is gone."""
        try:
            return Path(f"/proc/{pid}/status").read_text(errors="replace")
        except OSError:
            return ""

    def command_line(self, pid: int) -> list[str]:
        """The arguments of a process; empty once it is gone."""
        try:
            line = Path(f"/proc/{pid}/cmdline").read_bytes()
        except OSError:
            return []
        return [argument.decode(errors="replace") for argument in line.split(b"\0") if argument]

    def new_log_directory(self) -> Path:
        return Path(tempfile.mkdtemp(prefix=LOG_DIRECTORY_PREFIX))

    def remove_directory(self, directory: Path) -> None:
        shutil.rmtree(directory, ignore_errors=True)

    def launch(self, command: Sequence[str], log: Path) -> EmulatorProcess:
        """Start the emulator in a session of its own, with its output written to `log`.

        The new session keeps a Ctrl+C in the terminal from reaching it.
        """
        try:
            with log.open("wb") as output:
                process = subprocess.Popen(
                    list(command),
                    stdin=subprocess.DEVNULL,
                    stdout=output,
                    stderr=subprocess.STDOUT,
                    start_new_session=True,
                )
        except OSError as error:
            raise PortError(f"the emulator could not be started: {error}") from error
        return EmulatorProcess(process)

    def read_tail(self, path: Path, size: int) -> str:
        """The last `size` bytes of a file, or nothing if it cannot be read."""
        try:
            with path.open("rb") as file:
                end = file.seek(0, os.SEEK_END)
                file.seek(max(0, end - size))
                return file.read().decode(errors="replace")
        except OSError:
            return ""

    def kill_emulator(self, adb: str, server_port: int, serial: str) -> None:
        """Ask the emulator at `serial` to quit, through its console."""
        command = [adb, "-P", str(server_port), "-s", serial, "emu", "kill"]
        try:
            run = run_program(command, timeout=_KILL_TIMEOUT_SECONDS, capture=False)
            run.check(command, _KILL_TIMEOUT_SECONDS)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise PortError(f"emu kill failed: {error}") from error
