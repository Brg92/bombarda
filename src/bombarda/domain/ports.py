# SPDX-License-Identifier: Apache-2.0
"""Ports: what the core asks of a platform (domain model §5.1).

Adapters implement these abstract classes. A port is stateless (ADR-0012): the device is a
parameter, and a running capture or a started emulator lives in a handle. A `PlatformFactory`
keeps only the adapters it has made. Failures are raised as `PortError` subclasses, and a device
that cannot be reached raises `DeviceUnavailable` from any port. A crash of the target app is
data, never an exception.

Each port has a contract test suite in `tests/contracts/` that every implementation passes
(ADR-0003, ADR-0019).
"""

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import datetime
from pathlib import Path

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_result import CommandResult
from bombarda.domain.commands import ActionCommand
from bombarda.domain.crash import CaptureGap, CrashEvent
from bombarda.domain.device import DeviceInfo
from bombarda.domain.diagnostics import (
    AdbDeviceState,
    AdbServerReport,
    BombardaEmulator,
    JavaReport,
    RetraceReport,
    ToolReport,
)
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.secret import Placeholder, Secret


class DeviceDriver(ABC):
    """Find devices and act on them."""

    @abstractmethod
    async def list_devices(self) -> Sequence[DeviceInfo]:
        """Return the connected devices."""

    @abstractmethod
    async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]:
        """Return the third-party apps installed on the device.

        Each package is listed once, and the list is sorted by package name.
        """

    @abstractmethod
    async def install(self, device: DeviceId, artifact: AppArtifact) -> PackageName:
        """Install the app and return its package name."""

    @abstractmethod
    async def fetch_artifact(
        self, device: DeviceId, app: PackageName, destination: Path
    ) -> AppArtifact:
        """Copy the files of the installed app into the `destination` directory."""

    @abstractmethod
    async def execute(
        self,
        device: DeviceId,
        app: PackageName,
        command: ActionCommand,
        secrets: Mapping[Placeholder, Secret],
    ) -> CommandResult:
        """Carry out one command on the app.

        The values of `secrets` replace the placeholders of the text to type here and nowhere
        else, and the `detail` of the result is masked (ADR-0021). A command that does not
        succeed gives a `FAILED` result or raises `CommandFailed`; a kind of command the adapter
        cannot carry out raises `UnsupportedCommand`.
        """

    @abstractmethod
    async def is_running(self, device: DeviceId, app: PackageName) -> bool:
        """Whether the app has a running process."""

    @abstractmethod
    async def device_time(self, device: DeviceId) -> datetime:
        """Read the clock of the device, as an aware UTC time on the device's own clock.

        The session brackets the call with two readings of the host clock to find the offset
        between the two (state machine SM-12, ADR-0056), so the call does no more than the read.
        """


class StaticAnalyzer(ABC):
    """Read what an app declares, without running it."""

    @abstractmethod
    async def analyze(self, artifact: AppArtifact) -> AppMetadata:
        """Describe the app in these files, or raise `AnalysisFailed`."""


class CrashWatch(ABC):
    """One running capture of the crashes of an app."""

    @abstractmethod
    def events(self) -> AsyncIterator[CrashEvent | CaptureGap]:
        """Yield the crashes as they are captured, until the watch is closed.

        A `CaptureGap` is yielded, after the crashes it recovered, when an interruption of the
        capture has ended; a consumer that wants crashes only filters on the type (ADR-0050).
        Every implementation keeps these promises:

        - each crash is yielded once, even when several data sources report it;
        - the capture keeps working across restarts of the app;
        - a process death requested by a command is not yielded;
        - no yielded event contains a configured secret value;
        - `DeviceUnavailable` is raised if the capture is lost and cannot be resumed.
        """

    @abstractmethod
    async def close(self) -> None:
        """Stop the capture; calling it again does nothing.

        The iterator still yields the crashes captured before the call and then ends
        (state machine §5.7).
        """


class CrashSentinel(ABC):
    """Open captures of crashes."""

    @abstractmethod
    async def open(
        self, device: DeviceId, app: PackageName, secrets: Mapping[Placeholder, Secret]
    ) -> CrashWatch:
        """Start capturing and return once the capture is active.

        No crash caused after the call returns can be missed, and no crash that happened before
        the call is yielded (state machine §2.3). `secrets` are masked in all captured text.
        """


class RunningEmulator(ABC):
    """One virtual device that Bombarda started and therefore owns."""

    @property
    @abstractmethod
    def device(self) -> DeviceId:
        """The id under which `DeviceDriver.list_devices` reports it."""

    @abstractmethod
    async def stop(self) -> None:
        """Shut it down; calling it again does nothing. No other device is touched."""


class EmulatorLauncher(ABC):
    """Start virtual devices."""

    @abstractmethod
    async def start(self) -> RunningEmulator:
        """Start a virtual device and return once it has booted and accepts commands.

        Raises `PortError` when none can be started and `DeviceUnavailable` when the started one
        does not become ready in time. Nothing is left running when it raises or is cancelled.
        """


class HostDiagnostics(ABC):
    """Look at the host and its devices, for `doctor` (ADR-0039).

    Every method only reads: no server or emulator is started or stopped, and nothing is written.
    A program that is missing or does not answer is data in its report, not an exception.
    """

    @abstractmethod
    async def adb(self) -> ToolReport:
        """The `adb` that Bombarda would run."""

    @abstractmethod
    async def adb_server(self) -> AdbServerReport:
        """Where the adb server is expected and whether it answers there."""

    @abstractmethod
    async def adb_devices(self) -> Sequence[AdbDeviceState]:
        """Every device the server knows, ready or not.

        Raises `PortError` when the server cannot list them.
        """

    @abstractmethod
    async def usb_devices_without_access(self) -> Sequence[AdbDeviceState]:
        """The Android devices on the USB of this host that the user may not open (ADR-0044).

        Each has the state `NO_USB_ACCESS`; the server may not list it. Empty also where it
        cannot be told.
        """

    @abstractmethod
    async def aapt2(self) -> ToolReport:
        """The `aapt2` of the SDK."""

    @abstractmethod
    async def java(self) -> JavaReport:
        """The Java that the Android tools would use."""

    @abstractmethod
    async def retrace(self) -> RetraceReport:
        """R8 `retrace`, which deobfuscates stack traces."""

    @abstractmethod
    async def emulator(self) -> ToolReport:
        """The emulator binary. It is not run, so it has no version."""

    @abstractmethod
    async def acceleration_problem(self) -> str:
        """Why an emulator could not use hardware virtualization, or an empty string."""

    @abstractmethod
    async def emulators_left_running(self) -> Sequence[BombardaEmulator]:
        """The orphaned emulators, one for each: started by Bombarda, with no session left."""


class LlmEndpointProbe(ABC):
    """Ask a model server on this host what it serves, without sending a prompt (ADR-0039).

    Both methods raise `PortError` when the server does not answer, and for a URL that is not of
    this host or that holds credentials: no request leaves the host.
    """

    @abstractmethod
    async def ollama_models(self, base_url: str) -> Sequence[str]:
        """The names of the models of the Ollama server at `base_url`.

        Raises `PortError` too when what answers is not an Ollama server.
        """

    @abstractmethod
    async def http_status(self, url: str) -> int:
        """The status with which a `GET` of `url` is answered, a redirect included."""


class PlatformFactory(ABC):
    """Make the adapters of one platform (ADR-0036).

    The port grows with the slices: it declares only the adapters that exist. Making a factory or
    an adapter contacts no device and starts no process.
    """

    @abstractmethod
    def device_driver(self) -> DeviceDriver:
        """Return the driver of the platform, the same one at every call.

        Raise `PortError` when it cannot be made.
        """

    @abstractmethod
    def emulator_launcher(self) -> EmulatorLauncher:
        """Return the launcher of the platform, the same one at every call.

        Raise `PortError` when it cannot be made.
        """

    @abstractmethod
    def host_diagnostics(self) -> HostDiagnostics:
        """Return what looks at the host for the platform, the same one at every call."""

    @abstractmethod
    def static_analyzer(self) -> StaticAnalyzer:
        """Return the static analyzer of the platform, the same one at every call."""

    @abstractmethod
    def crash_sentinel(self) -> CrashSentinel:
        """Return the crash sentinel of the platform, the same one at every call.

        Making it starts no capture: that is what `CrashSentinel.open` does.
        """
