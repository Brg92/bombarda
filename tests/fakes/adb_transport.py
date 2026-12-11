# SPDX-License-Identifier: Apache-2.0
"""The transport of `AndroidDriver` over devices described by their answers."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from bombarda.domain.errors import CaptureFailed, DeviceUnavailable, PortError
from bombarda.infrastructure.platforms.android.transport.adb import ListedDevice


def getprop(**properties: str) -> str:
    """The output of `getprop`; `__` in a name stands for a dot."""
    return "".join(
        f"[{name.replace('__', '.')}]: [{value}]\n" for name, value in properties.items()
    )


@dataclass
class FakeAdbDevice:
    serial: str
    properties: str = ""
    probe: str = "2000"
    state: str = "device"
    packages: str = ""  # what `pm` lists
    versions: str = ""  # what is left of the package dump
    # Raised instead of answering, as a device that vanished after being listed does.
    failure: PortError | None = None
    paths: dict[str, str] = field(default_factory=dict[str, str])  # package: what `pm path` says
    files: dict[str, bytes] = field(default_factory=dict[str, bytes])  # path: content
    sizes: dict[str, str] = field(default_factory=dict[str, str])  # path: what `stat` says
    dumps: dict[str, str] = field(default_factory=dict[str, str])  # package: its version lines
    install_answer: tuple[int, str] = (0, "Success\n")
    install_failure: PortError | None = None
    lost_in_install: bool = False
    # Copying this path fails, and the device stops answering if `lost_in_pull`.
    unreadable: str | None = None
    lost_in_pull: bool = False


class FakeAdbTransport:
    def __init__(
        self,
        *devices: FakeAdbDevice,
        answers: bool = True,
        adb: str | None = "/usr/bin/adb",
        start_failure: PortError | None = None,
        host: str = "127.0.0.1",
    ) -> None:
        self.server_host = host
        self.server_port = 5037
        self.started_with: list[str] = []
        self.read: list[str] = []
        self.installed: list[tuple[str, str, list[Path], float]] = []  # adb, serial, files, timeout
        self._devices = devices
        self._answers = answers
        self._adb = adb
        self._start_failure = start_failure

    def server_answers(self) -> bool:
        return self._answers

    def system_adb(self) -> str | None:
        return self._adb

    def start_server(self, adb: str) -> None:
        if self._start_failure is not None:
            raise self._start_failure
        self.started_with.append(adb)
        self._answers = True

    def list_devices(self) -> Sequence[ListedDevice]:
        if not self._answers:
            raise PortError("connect to adb server failed")
        return [ListedDevice(device.serial, device.state) for device in self._devices]

    def devices_text(self) -> str:
        return "".join(f"{device.serial}\t{device.state}\n" for device in self.list_devices())

    def getprop(self, serial: str) -> str:
        self.read.append(serial)
        return self._answering(serial).properties

    def root_probe(self, serial: str) -> str:
        return self._find(serial).probe

    def third_party_packages(self, serial: str) -> str:
        return self._answering(serial).packages

    def package_versions(self, serial: str) -> str:
        return self._answering(serial).versions

    def package_version(self, serial: str, package: str) -> str:
        return self._answering(serial).dumps.get(package, "")

    def install_multiple(
        self, adb: str, serial: str, files: Sequence[Path], timeout: float
    ) -> tuple[int, str]:
        device = self._answering(serial)
        self.installed.append((adb, serial, list(files), timeout))
        if device.lost_in_install:
            device.failure = DeviceUnavailable(f"device {serial} cannot be reached")
        if device.install_failure is not None:
            raise device.install_failure
        return device.install_answer

    def package_paths(self, serial: str, package: str) -> str:
        return self._answering(serial).paths.get(package, "")

    def file_size(self, serial: str, path: str) -> str:
        device = self._answering(serial)
        return device.sizes.get(path, f"{len(device.files.get(path, b''))}\n")

    def pull(self, serial: str, remote: str, local: Path) -> None:
        device = self._answering(serial)
        content = device.files.get(remote, b"")
        if remote == device.unreadable:
            local.write_bytes(content[:1])
            if device.lost_in_pull:
                device.failure = DeviceUnavailable(f"device {serial} cannot be reached")
            raise CaptureFailed(f"{remote} could not be copied: connection lost")
        local.write_bytes(content)

    def _answering(self, serial: str) -> FakeAdbDevice:
        device = self._find(serial)
        if device.failure is not None:
            raise device.failure
        return device

    def _find(self, serial: str) -> FakeAdbDevice:
        for device in self._devices:
            if device.serial == serial:
                return device
        raise DeviceUnavailable(f"device '{serial}' not found")
