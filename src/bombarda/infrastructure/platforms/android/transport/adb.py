# SPDX-License-Identifier: Apache-2.0
"""Thin wrappers around the adb server: no parsing and no decisions (ADR-0019, ADR-0033).

Everything speaks the server's socket protocol. `adbutils` would also run `adb start-server`
whenever the server cannot be reached, with the binary embedded in its wheel as a last resort,
which Bombarda never does (ADR-0031): its connections are replaced here by ones that only
connect. Whoever uses this module starts the server, with the `adb` it names.
"""

# `adbutils` has no `py.typed`, and the type of `shell` holds unparameterized lists. Its untyped
# surface ends here: nothing it returns leaves this file as it is.
# pyright: reportMissingTypeStubs=false, reportUnknownMemberType=false

import shlex
import shutil
import socket
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from adbutils import AdbClient, AdbConnection
from adbutils.errors import AdbConnectionError, AdbError, AdbTimeout

from bombarda.domain.errors import CaptureFailed, DeviceUnavailable, InstallFailed, PortError
from bombarda.infrastructure.platforms.android.transport.process import (
    check_not_stopped,
    run_program,
    watch_socket,
)

# Read-only: it prints the uid of the shell and where `su` is, and never runs `su`.
ROOT_PROBE = "id -u; command -v su"
# Read-only: the apps without the system flag, for the current user (ADR-0037). The user is named
# by its number: Android 10 answers `--user current` with no package at all and no error.
THIRD_PARTY_PACKAGES = 'pm list packages -3 --user "$(am get-current-user)"'
# The lines of a package dump that are read.
_VERSION_LINES = r"'^  Package \[|^    versionCode=|^    versionName=|^Hidden system packages:'"
# Read-only: one dump of every package, cut on the device to the lines that are read.
PACKAGE_VERSIONS = f"dumpsys package packages | grep -E {_VERSION_LINES}"

_TIMEOUT_SECONDS = 10.0
_START_TIMEOUT_SECONDS = 20.0
# `start -W` answers when the activity has drawn. It is killed on the device after the first
# delay, and the answer is given up after the second.
_LAUNCH_WAIT_SECONDS = 10
_LAUNCH_ANSWER_SECONDS = 12.0
_LAUNCHER = "-a android.intent.action.MAIN -c android.intent.category.LAUNCHER"
# An intent is sent without `-W`: `am` answers at once, and is killed on the device after the
# first delay if it does not, as a broadcast to a receiver that hangs. The answer is given up
# after the second.
_INTENT_WAIT_SECONDS = 10
_INTENT_ANSWER_SECONDS = 12.0
# What reading from the socket raises besides `AdbError`.
_PROTOCOL_ERRORS = (AdbError, OSError, EOFError, ValueError)


def intent_command(arguments: Sequence[str]) -> str:
    """The device shell command that runs `cmd activity` with these arguments.

    This is the one place where intent values meet the shell: each argument is quoted, so a
    hostile value stays one argument of text. `cmd`, not the `am` script, for the reason given
    in `start_activity`.
    """
    quoted = " ".join(shlex.quote(argument) for argument in arguments)
    return f"timeout -s KILL {_INTENT_WAIT_SECONDS} cmd activity {quoted}"


@dataclass(frozen=True)
class ListedDevice:
    """One device as the adb server knows it."""

    serial: str
    state: str


class _ServerConnection(AdbConnection):
    """A connection that only connects, and closes itself when a request on it is refused."""

    def _safe_connect(self) -> socket.socket:
        return self._create_socket()

    def check_okay(self) -> None:
        # `adbutils` raises out of the call that would have returned the connection to its
        # owner, as for a device that the server does not know, and leaves the socket open.
        try:
            super().check_okay()
        except BaseException:
            self.close()
            raise


class _ServerClient(AdbClient):
    def __init__(self, host: str | None, port: int | None, timeout: float) -> None:
        super().__init__(host=host, port=port)
        self._timeout = timeout

    def make_connection(self, timeout: float | None = None) -> AdbConnection:
        # `adbutils` asks for ten minutes when it opens a device transport.
        check_not_stopped()
        connection = _ServerConnection(self.host, self.port)
        connection.conn.settimeout(self._timeout)
        watch_socket(connection.conn)
        return connection


class AdbTransport:
    """The calls Bombarda makes to the adb server. Every method blocks.

    Await them with `run_blocking`, so that a cancellation shuts their sockets down (ADR-0058).

    Without arguments the server is the one `adbutils` would use: `ANDROID_ADB_SERVER_HOST` and
    `ANDROID_ADB_SERVER_PORT`, else port 5037 of this host.
    """

    def __init__(
        self, host: str | None = None, port: int | None = None, timeout: float = _TIMEOUT_SECONDS
    ) -> None:
        self._client = _ServerClient(host, port, timeout)
        self._timeout = timeout

    @property
    def server_host(self) -> str:
        return self._client.host

    @property
    def server_port(self) -> int:
        return self._client.port

    def server_answers(self) -> bool:
        try:
            self._client.make_connection().close()
        except _PROTOCOL_ERRORS:
            return False
        return True

    def system_adb(self) -> str | None:
        """The `adb` on `PATH`."""
        return shutil.which("adb")

    def start_server(self, adb: str) -> None:
        """Start the adb server with `adb`. Call it with `run_blocking` (ADR-0053).

        The client forks the server, which must outlive it and Bombarda (ADR-0033, ADR-0044):
        it runs in the session of its own that `adb` gives it. So the client has no session of
        its own here, and a stop or a timeout ends the client alone, never a group that could
        hold the server.
        """
        command = [adb, "-P", str(self.server_port), "start-server"]
        try:
            # The output is discarded: a pipe could be kept open by the server left running.
            run = run_program(
                command, timeout=_START_TIMEOUT_SECONDS, capture=False, own_session=False
            )
            run.check(command, _START_TIMEOUT_SECONDS)
        except (OSError, ValueError, subprocess.SubprocessError) as error:
            raise PortError(f"the adb server could not be started: {error}") from error

    def list_devices(self) -> list[ListedDevice]:
        try:
            return [ListedDevice(info.serial, info.state) for info in self._client.list()]
        except AdbTimeout as error:
            raise DeviceUnavailable(f"listing the devices timed out: {error}") from error
        except _PROTOCOL_ERRORS as error:
            raise PortError(f"the devices could not be listed: {error}") from error

    def devices_text(self) -> str:
        """What the server answers to `host:devices`: a line of serial and state for each device.

        `list_devices` cuts a state at its first space, so `no permissions (...)` reads `no`.
        """
        try:
            connection = self._client.make_connection()
            try:
                connection.send_command("host:devices")
                connection.check_okay()
                return connection.read_string_block()
            finally:
                connection.close()
        except AdbTimeout as error:
            raise DeviceUnavailable(f"listing the devices timed out: {error}") from error
        except _PROTOCOL_ERRORS as error:
            raise PortError(f"the devices could not be listed: {error}") from error

    def getprop(self, serial: str) -> str:
        return self._shell(serial, "getprop")

    def device_config(self, serial: str) -> str:
        return self._shell(serial, "am get-config")

    def display_density(self, serial: str) -> str:
        return self._shell(serial, "wm density")

    def root_probe(self, serial: str) -> str:
        return self._shell(serial, ROOT_PROBE)

    def third_party_packages(self, serial: str) -> str:
        return self._shell(serial, THIRD_PARTY_PACKAGES)

    def package_versions(self, serial: str) -> str:
        return self._shell(serial, PACKAGE_VERSIONS)

    def package_version(self, serial: str, package: str) -> str:
        command = f"dumpsys package {shlex.quote(package)} | grep -E {_VERSION_LINES}"
        return self._shell(serial, command)

    def install_multiple(
        self, adb: str, serial: str, files: Sequence[Path], timeout: float
    ) -> tuple[int, str]:
        """Install the files as one app with `adb`; the exit code and everything it printed.

        `-H` and `-P` name the server the other calls talk to. When the time is up, or the session
        is cancelled while it runs, `adb` ends (ADR-0053): call this with `run_blocking`.
        """
        command = [adb, "-H", self.server_host, "-P", str(self.server_port), "-s", serial]
        command += ["install-multiple", "-r", *(str(file.absolute()) for file in files)]
        try:
            result = run_program(command, timeout=timeout)
        except (OSError, ValueError) as error:
            raise InstallFailed(f"adb could not be run: {error}") from error
        if result.code is None:
            raise InstallFailed(f"adb did not finish installing within {timeout:.0f} s")
        return result.code, (result.stdout + result.stderr).decode(errors="replace")

    def package_paths(self, serial: str, package: str) -> str:
        return self._shell(serial, f"pm path {shlex.quote(package)}")

    def file_size(self, serial: str, path: str) -> str:
        return self._shell(serial, f"stat -c %s {shlex.quote(path)}")

    def pull(self, serial: str, remote: str, local: Path) -> None:
        """Copy one file of the device, with the sync service of the server."""
        try:
            self._client.device(serial).sync.pull_file(remote, local)
        except _PROTOCOL_ERRORS as error:
            raise CaptureFailed(f"{remote} could not be copied: {error}") from error

    def resolve_launcher(self, serial: str, package: str) -> str:
        """The launcher activity the system picks for the package."""
        return self._package_command(serial, "resolve-activity", package)

    def launcher_activities(self, serial: str, package: str) -> str:
        """Every launcher activity of the package."""
        return self._package_command(serial, "query-activities", package)

    def start_activity(self, serial: str, component: str) -> str | None:
        """Force-stop the app, start the activity and wait until it has drawn.

        `None` when no answer came in time. The system keeps the output of the command open
        while it waits for the activity, even after the command itself is killed.
        """
        # `cmd`, not `am`: killing the `am` script would leave its `cmd` behind.
        command = (
            f"timeout -s KILL {_LAUNCH_WAIT_SECONDS} "
            f"cmd activity start -W -S -n {shlex.quote(component)}"
        )
        try:
            return self._shell(serial, command, _LAUNCH_ANSWER_SECONDS)
        except DeviceUnavailable as error:
            if isinstance(error.__cause__, (AdbTimeout, TimeoutError)):
                return None
            raise

    def send_intent(self, serial: str, arguments: Sequence[str]) -> str | None:
        """Run `cmd activity` with the arguments; what it printed.

        `None` when no answer came in time. A command that is killed on the device after its
        delay prints nothing, or what it had printed so far.
        """
        try:
            return self._shell(serial, intent_command(arguments), _INTENT_ANSWER_SECONDS)
        except DeviceUnavailable as error:
            if isinstance(error.__cause__, (AdbTimeout, TimeoutError)):
                return None
            raise

    def force_stop(self, serial: str, package: str) -> str:
        return self._shell(serial, f"am force-stop {shlex.quote(package)}")

    def pidof(self, serial: str, package: str) -> str:
        return self._shell(serial, f"pidof {shlex.quote(package)}")

    def device_epoch(self, serial: str) -> str:
        """The clock of the device: seconds since 1970 with nanoseconds."""
        return self._shell(serial, "date +%s.%N")

    def _package_command(self, serial: str, name: str, package: str) -> str:
        command = f"cmd package {name} --brief {_LAUNCHER} {shlex.quote(package)}"
        return self._shell(serial, command)

    def _shell(self, serial: str, command: str, timeout: float | None = None) -> str:
        try:
            return self._client.device(serial).shell(command, timeout=timeout or self._timeout)
        except AdbConnectionError as error:
            raise PortError(f"the adb server cannot be reached: {error}") from error
        except _PROTOCOL_ERRORS as error:
            raise DeviceUnavailable(f"device {serial} cannot be reached: {error}") from error
