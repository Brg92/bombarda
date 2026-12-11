# SPDX-License-Identifier: Apache-2.0
"""The `EmulatorLauncher` of Android: choose an AVD, boot it headless, stop it (ADR-0035).

Bombarda owns the process it starts, not a serial: an emulator whose ports are taken keeps
running without an error, and `emulator-<port>` is then somebody else's. So the serial is
trusted, and `emu kill` sent to its console, only while that process listens on both ports.
"""

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Protocol

from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.hosts import is_loopback
from bombarda.domain.identity import DeviceId
from bombarda.domain.ports import EmulatorLauncher, RunningEmulator
from bombarda.infrastructure.platforms.android.detection import parse_getprop
from bombarda.infrastructure.platforms.android.host import (
    parse_avd_list,
    parse_listeners,
    socket_inodes,
)
from bombarda.infrastructure.platforms.android.server import AdbServer, ensure_server
from bombarda.infrastructure.platforms.android.transport.adb import ListedDevice

_logger = logging.getLogger(__name__)

AVD_VARIABLE = "BOMBARDA_AVD"
_AVD_SETTING = "avd in the [emulator] table of the configuration file"
_SDK_VARIABLES = ("ANDROID_HOME", "ANDROID_SDK_ROOT")
# The console ports of `-port`; adb uses the next, odd one.
_CONSOLE_PORTS = range(5554, 5683, 2)
# No window and no audio. `-read-only` saves nothing in the AVD, `-no-snapshot` boots afresh
# instead of resuming what was last left there, and software rendering needs neither a display
# nor a working GPU driver.
_OPTIONS = (
    "-no-window",
    "-no-audio",
    "-no-boot-anim",
    "-read-only",
    "-no-snapshot",
    "-gpu",
    "software",
)
_TAIL_BYTES = 4096
_TAIL_LINES = 15
_REAP_SECONDS = 5.0


@dataclass(frozen=True)
class EmulatorTimeouts:
    """Seconds, and the number of ports tried when other processes take them."""

    boot: float = 180.0
    poll: float = 1.0
    stop: float = 30.0  # after `emu kill`; the emulator allows itself 20
    terminate: float = 10.0
    attempts: int = 3


class Adb(AdbServer, Protocol):
    """The blocking calls to the adb server. `AdbTransport` makes them."""

    def list_devices(self) -> Sequence[ListedDevice]: ...

    def getprop(self, serial: str) -> str: ...


class Process(Protocol):
    @property
    def pid(self) -> int: ...

    def poll(self) -> int | None: ...

    def terminate(self) -> None: ...

    def kill(self) -> None: ...

    def wait(self, timeout: float) -> int | None: ...


class Host(Protocol):
    """The blocking calls to the emulator and the host. `EmulatorTransport` makes them."""

    def which_emulator(self) -> str | None: ...

    def is_executable(self, path: str) -> bool: ...

    def list_avds(self, emulator: str) -> str: ...

    def kvm_exists(self) -> bool: ...

    def kvm_accessible(self) -> bool: ...

    def port_is_free(self, port: int) -> bool: ...

    def tcp_table(self) -> str: ...

    def open_files(self, pid: int) -> list[str]: ...

    def new_log_directory(self) -> Path: ...

    def remove_directory(self, directory: Path) -> None: ...

    def launch(self, command: Sequence[str], log: Path) -> Process: ...

    def read_tail(self, path: Path, size: int) -> str: ...

    def kill_emulator(self, adb: str, server_port: int, serial: str) -> None: ...


class _PortTaken(Exception):
    """Somebody else listens on a port chosen for the emulator."""


class AndroidEmulatorLauncher(EmulatorLauncher):
    def __init__(
        self,
        adb: Adb,
        host: Host,
        environ: Mapping[str, str],
        *,
        configured_avd: str | None = None,
        timeouts: EmulatorTimeouts | None = None,
        extra_options: Sequence[str] = (),
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        """`environ` names the SDK and the AVD, which `configured_avd` names when it does not.

        `extra_options` go to the emulator as they are.
        """
        self._adb = adb
        self._host = host
        self._environ = environ
        self._configured_avd = configured_avd
        self._timeouts = timeouts or EmulatorTimeouts()
        self._extra_options = tuple(extra_options)
        self._clock = clock
        self._sleep = sleep

    async def start(self) -> RunningEmulator:
        server = self._adb.server_host
        if not is_loopback(server):
            raise PortError(
                f"an emulator can only be started when the adb server is on this host, not {server}"
            )
        binary = await asyncio.to_thread(self._binary)
        await asyncio.to_thread(self._check_acceleration)
        await ensure_server(self._adb)
        avd = self._avd(parse_avd_list(await asyncio.to_thread(self._host.list_avds, binary)))
        taken: set[int] = set()
        for _ in range(self._timeouts.attempts):
            port = await self._free_port(taken)
            emulator = self._launch(binary, avd, port)
            try:
                await self._wait_for_boot(emulator)
            except _PortTaken:
                _logger.warning("port %d was taken while the emulator started", port)
                taken.add(port)
                await emulator.stop()
            except asyncio.CancelledError:
                await emulator.stop()
                raise
            except BaseException:
                await emulator.shut_down()  # the log stays, for the error message names it
                raise
            else:
                return emulator
        ports = ", ".join(str(port) for port in sorted(taken))
        raise PortError(f"no emulator could be started: its ports were taken (tried {ports})")

    def _binary(self) -> str:
        """The emulator of the SDK named by the environment, else the one on `PATH`."""
        for variable in _SDK_VARIABLES:
            if root := self._environ.get(variable):
                candidate = str(PurePath(root, "emulator", "emulator"))
                if self._host.is_executable(candidate):
                    return candidate
        found = self._host.which_emulator()
        # `tools/emulator` is the launcher of old SDKs, which cannot start current system images.
        if found is not None and PurePath(found).parent.name != "tools":
            return found
        raise PortError(
            "the Android emulator was not found: install the Android Emulator package of the SDK, "
            "set ANDROID_HOME, or run `bombarda doctor`"
        )

    def _check_acceleration(self) -> None:
        if not self._host.kvm_exists():
            raise PortError(
                "/dev/kvm is missing: the emulator needs hardware virtualization. Enable it in "
                "the firmware and load the kvm kernel module"
            )
        if not self._host.kvm_accessible():
            raise PortError(
                "/dev/kvm is not readable and writable: add your user to the `kvm` group (or fix "
                "its udev rule) and log in again"
            )

    def _avd(self, avds: Sequence[str]) -> str:
        wanted, source = self._environ.get(AVD_VARIABLE, ""), AVD_VARIABLE
        if not wanted and self._configured_avd:
            wanted, source = self._configured_avd, _AVD_SETTING
        listed = ", ".join(avds)
        if not avds:
            raise PortError("there is no AVD: create one with Android Studio or `avdmanager`")
        if wanted:
            if wanted not in avds:
                raise PortError(f"{source} names no AVD: {wanted!r}; available: {listed}")
            return wanted
        if len(avds) > 1:
            raise PortError(
                f"several AVDs exist, set {AVD_VARIABLE} or {_AVD_SETTING} to one of: {listed}"
            )
        return avds[0]

    async def _free_port(self, taken: set[int]) -> int:
        """The lowest console port that, with its adb port, nobody uses or knows."""
        listed = {device.serial for device in await asyncio.to_thread(self._adb.list_devices)}
        for port in _CONSOLE_PORTS:
            if port in taken or _serial(port) in listed:
                continue
            if all([await asyncio.to_thread(self._host.port_is_free, n) for n in (port, port + 1)]):
                return port
        raise PortError(
            f"no free emulator port between {_CONSOLE_PORTS[0]} and {_CONSOLE_PORTS[-1]}"
        )

    def _launch(self, binary: str, avd: str, port: int) -> "_StartedEmulator":
        directory = self._host.new_log_directory()
        log = directory / "emulator.log"
        command = (binary, "-avd", avd, *_OPTIONS, "-port", str(port), *self._extra_options)
        _logger.info("starting the emulator %s on port %d", avd, port)
        try:
            # Not in a thread: a cancellation there would lose the process just started.
            process = self._host.launch(command, log)
        except PortError:
            self._host.remove_directory(directory)
            raise
        return _StartedEmulator(self._adb, self._host, self._timeouts, process, port, directory)

    async def _wait_for_boot(self, emulator: "_StartedEmulator") -> None:
        deadline = self._clock() + self._timeouts.boot
        while True:
            # Read before the exit code: an emulator whose ports are taken may or may not exit.
            owned, foreign = await asyncio.to_thread(emulator.ports)
            if foreign:
                raise _PortTaken
            code = emulator.process.poll()
            if code is not None:
                raise DeviceUnavailable(emulator.failure(f"exited with code {code} before booting"))
            if owned and await self._booted(emulator.device.value):
                return
            if self._clock() >= deadline:
                problem = f"did not boot within {self._timeouts.boot:g} seconds"
                raise DeviceUnavailable(emulator.failure(problem))
            # adb has no event for the end of the boot, so it is asked for.
            await self._sleep(self._timeouts.poll)

    async def _booted(self, serial: str) -> bool:
        try:
            listed = await asyncio.to_thread(self._adb.list_devices)
            if all(device.serial != serial or device.state != "device" for device in listed):
                return False
            properties = parse_getprop(await asyncio.to_thread(self._adb.getprop, serial))
        except PortError:  # not answering yet
            return False
        return properties.get("sys.boot_completed") == "1"


class _StartedEmulator(RunningEmulator):
    def __init__(
        self,
        adb: Adb,
        host: Host,
        timeouts: EmulatorTimeouts,
        process: Process,
        port: int,
        directory: Path,
    ) -> None:
        self.process = process
        self._adb = adb
        self._host = host
        self._timeouts = timeouts
        self._port = port
        self._directory = directory

    @property
    def device(self) -> DeviceId:
        return DeviceId(_serial(self._port))

    def ports(self) -> tuple[bool, bool]:
        """Whether the process listens on both its ports, and whether another one does."""
        listeners = parse_listeners(self._host.tcp_table())
        mine = socket_inodes(self._host.open_files(self.process.pid))
        wanted = [listeners.get(port, frozenset()) for port in (self._port, self._port + 1)]
        return all(held & mine for held in wanted), any(held - mine for held in wanted)

    def failure(self, problem: str) -> str:
        log = self._directory / "emulator.log"
        tail = self._host.read_tail(log, _TAIL_BYTES).splitlines()[-_TAIL_LINES:]
        return "\n".join([f"the emulator {problem}; its log is {log}", *tail])

    async def stop(self) -> None:
        try:
            await self.shut_down()
        finally:  # also when cancelled: the process is gone then too
            self._host.remove_directory(self._directory)

    async def shut_down(self) -> None:
        """End the process, politely if possible; it is gone when this returns or is cancelled."""
        process = self.process
        try:
            if process.poll() is None and await self._ask_to_quit():
                await asyncio.to_thread(process.wait, self._timeouts.stop)
            if process.poll() is None:
                process.terminate()
                await asyncio.to_thread(process.wait, self._timeouts.terminate)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(_REAP_SECONDS)

    async def _ask_to_quit(self) -> bool:
        """Send `emu kill`, but only to a console this process is listening on."""
        listeners = await asyncio.to_thread(self._host.tcp_table)
        mine = socket_inodes(await asyncio.to_thread(self._host.open_files, self.process.pid))
        if not parse_listeners(listeners).get(self._port, frozenset()) & mine:
            return False
        adb = await asyncio.to_thread(self._adb.system_adb)
        if adb is None:
            return False
        try:
            await asyncio.to_thread(
                self._host.kill_emulator, adb, self._adb.server_port, self.device.value
            )
        except PortError as error:
            _logger.warning("%s", error)
            return False
        return True


def _serial(port: int) -> str:
    return f"emulator-{port}"
