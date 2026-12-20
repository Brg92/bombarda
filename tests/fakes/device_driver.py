# SPDX-License-Identifier: Apache-2.0
"""A `DeviceDriver` over fake devices."""

import shutil
from collections.abc import Awaitable, Callable, Mapping, Sequence
from datetime import datetime
from pathlib import Path

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import (
    ActionCommand,
    ClearAppDataCommand,
    InputTextCommand,
    KillProcessCommand,
    LaunchAppCommand,
    RevokePermissionCommand,
    StopAppCommand,
)
from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import (
    CaptureFailed,
    CommandFailed,
    InstallFailed,
    InvariantViolation,
    PortError,
)
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.ports import DeviceDriver
from bombarda.domain.secret import Placeholder, Secret, TextTemplate, mask_secrets
from tests.fakes.device import (
    NEEDS_SPLIT,
    FakeDevice,
    ProcessState,
    find_device,
    write_package,
)


class FakeDeviceDriver(DeviceDriver):
    """Records the commands it executes and can be told how one of them turns out."""

    def __init__(self, *devices: FakeDevice) -> None:
        self.executed: list[ActionCommand] = []
        self._devices = devices
        self._outcomes: dict[int, CommandResult | PortError] = {}
        # What a session test adds: a command that takes time on the clock of the test, and
        # reactions that run once a command has had its effect (`index` counts from 0).
        self.sleep: Callable[[float], Awaitable[None]] | None = None
        self.latency: Callable[[ActionCommand], float] = lambda _: 0.0
        self.reactions: list[Callable[[ActionCommand, int], None]] = []

    def answer(self, position: int, outcome: CommandResult | PortError) -> None:
        """Make the command executed at `position`, from 0, return or raise `outcome`."""
        self._outcomes[position] = outcome

    async def list_devices(self) -> Sequence[DeviceInfo]:
        return [device.info for device in self._devices if device.connected]

    async def list_apps(self, device: DeviceId) -> Sequence[InstalledApp]:
        target = find_device(self._devices, device)
        return [
            InstalledApp(app, *target.versions.get(app, (None, None)))
            for app in sorted(target.apps, key=lambda app: app.value)
        ]

    async def install(self, device: DeviceId, artifact: AppArtifact) -> PackageName:
        app = _read_package(artifact)
        target = find_device(self._devices, device)
        target.apps.add(app)
        target.stop(app)
        return app

    async def fetch_artifact(
        self, device: DeviceId, app: PackageName, destination: Path
    ) -> AppArtifact:
        target = find_device(self._devices, device)
        if app not in target.apps:
            raise CaptureFailed(f"{app.value} is not installed")
        files = target.files.get(app)
        if files is None:
            return write_package(destination / f"{app.value}.apk", app)
        copies = [Path(shutil.copy(file, destination / file.name)) for file in files]
        return AppArtifact(copies[0], tuple(copies[1:]))

    async def execute(
        self,
        device: DeviceId,
        app: PackageName,
        command: ActionCommand,
        secrets: Mapping[Placeholder, Secret],
    ) -> CommandResult:
        index = len(self.executed)
        result = await self._execute(device, app, command, secrets)
        for reaction in self.reactions:
            reaction(command, index)
        return result

    async def _execute(
        self,
        device: DeviceId,
        app: PackageName,
        command: ActionCommand,
        secrets: Mapping[Placeholder, Secret],
    ) -> CommandResult:
        target = find_device(self._devices, device)
        outcome = self._outcomes.pop(len(self.executed), None)
        self.executed.append(command)
        if self.sleep is not None and (delay := self.latency(command)) > 0:
            await self.sleep(delay)
        if isinstance(outcome, PortError):
            raise outcome
        if outcome is not None:
            return outcome
        if app not in target.apps:
            return CommandResult(CommandStatus.FAILED, f"{app.value} is not installed")
        match command:
            case LaunchAppCommand():
                target.launch(app)
            case (
                StopAppCommand()
                | KillProcessCommand()
                | ClearAppDataCommand()
                | RevokePermissionCommand()
            ):
                target.stop(app)
            case InputTextCommand(text=text):
                typed = _fill(text, secrets)
                target.focused_text += typed
                return CommandResult(CommandStatus.DONE, mask_secrets(f"typed {typed}", secrets))
            case _:
                pass
        return CommandResult(CommandStatus.DONE)

    async def is_running(self, device: DeviceId, app: PackageName) -> bool:
        return find_device(self._devices, device).state(app) is ProcessState.RUNNING

    async def device_time(self, device: DeviceId) -> datetime:
        return find_device(self._devices, device).time()


def _read_package(artifact: AppArtifact) -> PackageName:
    path = artifact.base
    try:
        text = path.read_text(encoding="utf-8")
        app = PackageName(text.removesuffix(NEEDS_SPLIT))
    except (OSError, UnicodeDecodeError, InvariantViolation) as error:
        raise InstallFailed(f"{path.name} cannot be installed") from error
    if text.endswith(NEEDS_SPLIT) and not artifact.splits:
        raise InstallFailed(f"{path.name} cannot be installed without its split")
    return app


def _fill(text: TextTemplate, secrets: Mapping[Placeholder, Secret]) -> str:
    pieces: list[str] = []
    for part in text.parts:
        if not isinstance(part, Placeholder):
            pieces.append(part)
        elif part in secrets:
            pieces.append(secrets[part].reveal())
        else:
            raise CommandFailed(f"no value is configured for {part.value}")
    return "".join(pieces)
