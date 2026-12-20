# SPDX-License-Identifier: Apache-2.0
"""The `DeviceDriver` of Android (spec §7).

Detection rules and the adb server: ADR-0033. Third-party apps: ADR-0037. Install, launch and
stop: ADR-0040. `.apks` archives: ADR-0041.
"""

import asyncio
import logging
import tempfile
from collections.abc import Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import (
    ActionCommand,
    KillProcessCommand,
    LaunchAppCommand,
    SendIntentCommand,
    StopAppCommand,
)
from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import (
    CaptureFailed,
    DeviceUnavailable,
    InstallFailed,
    InvariantViolation,
    PortError,
)
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.intent import IntentSpec
from bombarda.domain.ports import DeviceDriver
from bombarda.domain.secret import Placeholder, Secret, mask_secrets
from bombarda.infrastructure.platforms import NOT_READY_RECORD
from bombarda.infrastructure.platforms.android.apk import ApkReader
from bombarda.infrastructure.platforms.android.apks import extract_apks, is_apks, read_toc
from bombarda.infrastructure.platforms.android.detection import (
    device_info,
    is_rooted,
    parse_device_states,
    parse_getprop,
)
from bombarda.infrastructure.platforms.android.device_spec import (
    DeviceSpec,
    parse_device_spec,
    property_density,
)
from bombarda.infrastructure.platforms.android.install import (
    InstallSet,
    check_complete,
    check_install_output,
    check_installed,
    install_timeout,
)
from bombarda.infrastructure.platforms.android.intents import (
    IntentRefused,
    intent_arguments,
    intent_failure,
)
from bombarda.infrastructure.platforms.android.lifecycle import (
    no_launcher,
    parse_device_epoch,
    parse_launcher,
    parse_pidof,
    start_failure,
)
from bombarda.infrastructure.platforms.android.packages import (
    files_to_pull,
    parse_file_size,
    parse_package_list,
    parse_package_paths,
    parse_package_versions,
)
from bombarda.infrastructure.platforms.android.selection import select_apks
from bombarda.infrastructure.platforms.android.server import AdbServer, ensure_server
from bombarda.infrastructure.platforms.android.transport.aapt2 import Aapt2Transport
from bombarda.infrastructure.platforms.android.transport.process import run_blocking

_logger = logging.getLogger(__name__)


class Transport(AdbServer, Protocol):
    """The blocking calls the driver needs. `AdbTransport` makes them."""

    def devices_text(self) -> str: ...

    def getprop(self, serial: str) -> str: ...

    def device_config(self, serial: str) -> str: ...

    def display_density(self, serial: str) -> str: ...

    def root_probe(self, serial: str) -> str: ...

    def third_party_packages(self, serial: str) -> str: ...

    def package_versions(self, serial: str) -> str: ...

    def package_paths(self, serial: str, package: str) -> str: ...

    def file_size(self, serial: str, path: str) -> str: ...

    def pull(self, serial: str, remote: str, local: Path) -> None: ...

    def package_version(self, serial: str, package: str) -> str: ...

    def install_multiple(
        self, adb: str, serial: str, files: Sequence[Path], timeout: float
    ) -> tuple[int, str]: ...

    def resolve_launcher(self, serial: str, package: str) -> str: ...

    def launcher_activities(self, serial: str, package: str) -> str: ...

    def start_activity(self, serial: str, component: str) -> str | None: ...

    def send_intent(self, serial: str, arguments: Sequence[str]) -> str | None: ...

    def force_stop(self, serial: str, package: str) -> str: ...

    def pidof(self, serial: str, package: str) -> str: ...

    def device_epoch(self, serial: str) -> str: ...


class AndroidDriver(DeviceDriver):
    def __init__(
        self,
        transport: Transport,
        apks: ApkReader | None = None,
        timeout_for: Callable[[int], float] = install_timeout,
    ) -> None:
        """`timeout_for` gives the seconds an install of that many bytes may take."""
        self._transport = transport
        self._apks = apks or ApkReader(Aapt2Transport())
        self._timeout_for = timeout_for

    async def list_devices(self) -> Sequence[DeviceInfo]:
        await self._ensure_server()
        devices: list[DeviceInfo] = []
        # The whole answer of the server: `adbutils` would cut a state at its first space.
        answer = await asyncio.to_thread(self._transport.devices_text)
        for listed in parse_device_states(answer):
            if not listed.usable:
                # Said out loud: an emulator may be started while this device waits (ADR-0035).
                _logger.warning(
                    "not using device %s: it is %s; %s",
                    listed.serial,
                    listed.state_name,
                    listed.hint,
                    extra={NOT_READY_RECORD: listed.serial},
                )
                continue
            device = await self._describe(listed.serial)
            if device is not None:
                devices.append(device)
        return devices

    async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]:
        await self._ensure_server()
        listed = await asyncio.to_thread(self._transport.third_party_packages, device.value)
        packages = parse_package_list(listed)
        dumped = await asyncio.to_thread(self._transport.package_versions, device.value)
        versions = parse_package_versions(dumped)
        if packages and versions.keys().isdisjoint(packages):
            _logger.warning(
                "device %s: the package dump has no entry for any listed app (%d), "
                "so no version is known",
                device.value,
                len(packages),
            )
        return [
            InstalledApp(package, *versions.get(package, (None, None)))
            for package in sorted(packages, key=lambda package: package.value)
        ]

    async def install(self, device: DeviceId, artifact: AppArtifact) -> PackageName:
        """Install an app over any version already there.

        The artifact is a single APK, a base with its splits, or a `.apks` archive on its own, of
        which the splits for this device are taken. The files are checked to make one whole app,
        and what the device holds afterwards is compared with them, so `Success` alone is never
        taken.
        """
        if await asyncio.to_thread(is_apks, artifact.base):
            return await self._install_archive(device, artifact)
        return await self._install_files(device, (artifact.base, *artifact.splits))

    async def _install_archive(self, device: DeviceId, artifact: AppArtifact) -> PackageName:
        archive = artifact.base
        if artifact.splits:
            raise InstallFailed(f"{archive.name} is a set of APKs (.apks): give it without others")
        toc = await asyncio.to_thread(read_toc, archive)
        await self._reach(device)
        spec = await asyncio.to_thread(self._device_spec, device.value)
        members = select_apks(toc, spec)
        with tempfile.TemporaryDirectory(prefix="bombarda-apks-") as folder:
            files = await asyncio.to_thread(extract_apks, archive, members, Path(folder))
            return await self._install_files(device, files)

    def _device_spec(self, serial: str) -> DeviceSpec:
        properties = parse_getprop(self._transport.getprop(serial))
        configuration = self._transport.device_config(serial)
        density = ""
        if property_density(properties) is None:
            density = self._transport.display_density(serial)
        return parse_device_spec(properties, configuration, density)

    async def _install_files(self, device: DeviceId, files: tuple[Path, ...]) -> PackageName:
        expected, size = await run_blocking(self._read_set, files)
        await self._reach(device)
        adb = await asyncio.to_thread(self._transport.system_adb)
        if adb is None:
            raise PortError(
                "no adb on PATH: install the Android platform-tools or run `bombarda doctor`"
            )
        timeout = self._timeout_for(size)
        try:
            exit_code, output = await run_blocking(
                self._transport.install_multiple, adb, device.value, files, timeout
            )
            check_install_output(exit_code, output)
        except PortError:
            await self._reach(device)  # a lost device says so, whatever `adb` reported
            raise
        await self._check_installed(device, expected)
        return expected.package

    async def fetch_artifact(
        self, device: DeviceId, app: PackageName, destination: Path
    ) -> AppArtifact:
        """Copy every file of `pm path`, each under its name on the device.

        The files are the set of this device: one ABI, one density and its languages. When one
        cannot be copied whole, none is left behind.
        """
        await self._ensure_server()
        files = files_to_pull(await self._package_paths(device, app))
        if not files:
            raise CaptureFailed(f"{app.value} is not installed on {device.value}")
        pulled: list[Path] = []
        try:
            for remote, name in files:
                pulled.append(destination / name)
                await self._pull(device, remote, pulled[-1])
        except BaseException:
            for path in pulled:
                path.unlink(missing_ok=True)
            raise
        return AppArtifact(pulled[0], tuple(pulled[1:]))

    async def execute(
        self,
        device: DeviceId,
        app: PackageName,
        command: ActionCommand,
        secrets: Mapping[Placeholder, Secret],
    ) -> CommandResult:
        """Launch or stop the app, or send it an intent; none of them reports a crash.

        A launch stops the app first. A refused intent is a failed result: a crash is what the
        sentinel reports, whether the intent causes it or not.
        """
        match command:
            case LaunchAppCommand():
                failure = await self._launch(device, app)
            case StopAppCommand():
                failure = await self._stop(device, app)
            case SendIntentCommand(intent=intent):
                failure = await self._send_intent(device, app, intent)
            case KillProcessCommand():
                raise NotImplementedError("M3")
            case _:
                raise NotImplementedError("M4")
        if failure is None:
            return CommandResult(CommandStatus.DONE)
        return CommandResult(CommandStatus.FAILED, mask_secrets(failure, secrets))

    async def is_running(self, device: DeviceId, app: PackageName) -> bool:
        await self._ensure_server()
        return parse_pidof(await asyncio.to_thread(self._transport.pidof, device.value, app.value))

    async def device_time(self, device: DeviceId) -> datetime:
        await self._ensure_server()
        return parse_device_epoch(
            await asyncio.to_thread(self._transport.device_epoch, device.value)
        )

    async def _ensure_server(self) -> None:
        await ensure_server(self._transport)

    async def _reach(self, device: DeviceId) -> None:
        """Raise `DeviceUnavailable` unless the device answers."""
        await self._ensure_server()
        await asyncio.to_thread(self._transport.getprop, device.value)

    def _read_set(self, files: Sequence[Path]) -> tuple[InstallSet, int]:
        """What the files install and their size. It blocks."""
        expected = check_complete([self._apks.read(file) for file in files])
        return expected, sum(file.stat().st_size for file in files)

    async def _check_installed(self, device: DeviceId, expected: InstallSet) -> None:
        paths = await self._package_paths(device, expected.package)
        dump = await asyncio.to_thread(
            self._transport.package_version, device.value, expected.package.value
        )
        _, version_code = parse_package_versions(dump).get(expected.package, (None, None))
        check_installed(expected, paths, version_code)

    async def _launch(self, device: DeviceId, app: PackageName) -> str | None:
        """Start the launcher activity, after a force stop; why it did not start, if so.

        After repeated crashes the system keeps the dead process behind its error dialog, which
        swallows a plain start (S-01), so the stop is not left to the caller.

        A refused start is answered at once. No answer means that the activity was started and
        never drew, as when it crashes on its way (seen on Android 10): that is a crash for
        whoever watches the app, not a failed launch.
        """
        await self._ensure_server()
        component = await self._launcher(device, app)
        answer = await asyncio.to_thread(self._transport.start_activity, device.value, component)
        if answer is None:
            await self._reach(device)
            _logger.warning("%s was started but did not draw in time", app.value)
            return None
        return start_failure(answer)

    async def _send_intent(
        self, device: DeviceId, app: PackageName, intent: IntentSpec
    ) -> str | None:
        """Send the intent; why it was not delivered, if so (ADR-0051).

        No answer in time is not a failure: the intent was most likely delivered and its target
        did not finish, which is for whoever watches the app, as with a launch.
        """
        component = intent.component
        if component is not None and component.package != app:
            return f"the intent is for {component.package.value}, not for {app.value}"
        try:
            arguments = intent_arguments(intent)
        except IntentRefused as refusal:
            return str(refusal)
        await self._ensure_server()
        answer = await asyncio.to_thread(self._transport.send_intent, device.value, arguments)
        if answer is None:
            await self._reach(device)
            _logger.warning("an intent was sent to %s and nothing answered in time", app.value)
            return None
        return intent_failure(answer)

    async def _launcher(self, device: DeviceId, app: PackageName) -> str:
        serial, package = device.value, app.value
        answer = await asyncio.to_thread(self._transport.resolve_launcher, serial, package)
        component = parse_launcher(answer, app)
        if component is None:
            answer = await asyncio.to_thread(self._transport.launcher_activities, serial, package)
            component = parse_launcher(answer, app)
        if component is None:
            raise no_launcher(answer, app)
        return component

    async def _stop(self, device: DeviceId, app: PackageName) -> str | None:
        await self._ensure_server()
        answer = await asyncio.to_thread(self._transport.force_stop, device.value, app.value)
        return answer.strip() or None

    async def _package_paths(self, device: DeviceId, app: PackageName) -> list[str]:
        listed = await asyncio.to_thread(self._transport.package_paths, device.value, app.value)
        return parse_package_paths(listed)

    async def _pull(self, device: DeviceId, remote: str, local: Path) -> None:
        answer = await asyncio.to_thread(self._transport.file_size, device.value, remote)
        size = parse_file_size(answer, remote)
        try:
            await asyncio.to_thread(self._transport.pull, device.value, remote, local)
        except PortError:
            await self._reach(device)  # a lost device says so, whatever the copy reported
            raise
        copied = (await asyncio.to_thread(local.stat)).st_size
        if copied != size:
            raise CaptureFailed(f"{remote} was copied only in part: {copied} of {size} bytes")

    async def _describe(self, serial: str) -> DeviceInfo | None:
        """Read one device; `None` when it vanished or its answers are unusable."""
        try:
            properties = await asyncio.to_thread(self._transport.getprop, serial)
            probe = await asyncio.to_thread(self._transport.root_probe, serial)
            return device_info(serial, parse_getprop(properties), is_rooted(probe))
        except DeviceUnavailable:
            return None
        except InvariantViolation as error:
            _logger.warning("skipping device %s: %s", serial, error)
            return None
