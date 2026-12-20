# SPDX-License-Identifier: Apache-2.0
"""The state that the fake driver acts on and the fake sentinel watches.

A package file of this platform is a text file that holds the package name, with a second line
`needs-split` when the app does not work without a split.
"""

from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from enum import Enum
from itertools import count
from pathlib import Path
from typing import Protocol

from bombarda.domain.artifact import AppArtifact
from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource
from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.stack_trace import StackTrace

_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


class ProcessState(Enum):
    STOPPED = "stopped"
    RUNNING = "running"
    # The system keeps the dead process behind its error dialog and swallows a start (S-01).
    DEAD = "dead"


class CrashListener(Protocol):
    """What the device reports to."""

    def receive(self, report: CrashEvent) -> None: ...

    def lose(self) -> None: ...


NEEDS_SPLIT = "\nneeds-split"


def write_package(path: Path, package: PackageName, *, needs_split: bool = False) -> AppArtifact:
    """Create a package file of this platform."""
    path.write_text(package.value + (NEEDS_SPLIT if needs_split else ""), encoding="utf-8")
    return AppArtifact(path)


def device_info(device_id: str = "fake-device") -> DeviceInfo:
    return DeviceInfo(
        id=DeviceId(device_id),
        kind=DeviceKind.VIRTUAL,
        link=DeviceLink.LOCAL,
        model="Fake",
        os_api_level=36,
        rooted=False,
        abis=("x86_64",),
    )


class FakeDevice:
    """One device with its installed apps, their processes and the open captures."""

    def __init__(self, info: DeviceInfo | None = None, apps: Iterable[PackageName] = ()) -> None:
        self.info = info or device_info()
        self.apps = set(apps)
        # Name and code of the apps whose version the device reports.
        self.versions: dict[PackageName, tuple[str | None, int | None]] = {}
        # The files `fetch_artifact` copies for an app, base first; else one package file.
        self.files: dict[PackageName, tuple[Path, ...]] = {}
        self.processes: dict[PackageName, ProcessState] = {}
        self.focused_text = ""
        self.connected = True
        self.listeners: list[tuple[PackageName, CrashListener]] = []
        self._crashes = count(1)
        # The device clock is the host clock plus this skew, read through `host_now`.
        self.clock_skew = timedelta()
        self.host_now: Callable[[], datetime] = lambda: datetime.now(UTC)

    def time(self) -> datetime:
        """The time the device clock shows."""
        return self.host_now() + self.clock_skew

    def state(self, app: PackageName) -> ProcessState:
        return self.processes.get(app, ProcessState.STOPPED)

    def launch(self, app: PackageName) -> None:
        if self.state(app) is ProcessState.STOPPED:
            self.processes[app] = ProcessState.RUNNING

    def stop(self, app: PackageName) -> None:
        self.processes[app] = ProcessState.STOPPED

    def crash(
        self,
        app: PackageName,
        *,
        message: str = "boom",
        kind: CrashKind = CrashKind.JAVA,
        occurred_at: datetime | None = None,
    ) -> None:
        """Fail now: a failure kills the process, and the crash is reported."""
        if kind.is_failure:
            self.processes[app] = ProcessState.DEAD
        self.report(app, message=message, kind=kind, occurred_at=occurred_at)

    def report(
        self,
        app: PackageName,
        *,
        message: str = "boom",
        kind: CrashKind = CrashKind.JAVA,
        occurred_at: datetime | None = None,
    ) -> None:
        """Report a crash without touching any process, as a late report does.

        Like a real platform, it reports each crash twice: in the log stream, with the
        evidence, and in a system record, without a stack.
        """
        number = next(self._crashes)
        error_type = "java.lang.IllegalStateException"
        when = occurred_at or _EPOCH + timedelta(seconds=number)
        sources = (
            (
                CrashSource.LOG_STREAM,
                StackTrace(error_type, message, ()),
                f"{error_type}: {message}",
            ),
            (CrashSource.SYSTEM_EVENT, None, f"am_crash {app.value}"),
        )
        for source, stack, raw_report in sources:
            event = CrashEvent(
                id=f"crash-{number}",
                kind=kind,
                package=app,
                process=app.value,
                pid=1000 + number,
                occurred_at=when,
                error_type=error_type,
                source=source,
                stack=stack,
                raw_report=raw_report,
            )
            for watched, listener in self.listeners:
                if watched == app:
                    listener.receive(event)

    def disconnect(self) -> None:
        self.connected = False
        for _, listener in self.listeners:
            listener.lose()
        self.listeners.clear()


def find_device(devices: Iterable[FakeDevice], wanted: DeviceId) -> FakeDevice:
    for device in devices:
        if device.info.id == wanted and device.connected:
            return device
    raise DeviceUnavailable(f"device {wanted.value} cannot be reached")
