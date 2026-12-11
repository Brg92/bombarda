# SPDX-License-Identifier: Apache-2.0
"""The Android devices on USB that the user may not open (ADR-0044).

A heuristic of Linux: sysfs describes every USB device and anyone can read it, and the node the
device is used through says who may.
"""

from typing import Protocol

from bombarda.domain.diagnostics import NO_USB_ACCESS, AdbDeviceState

SYSFS_DEVICES = "/sys/bus/usb/devices"
DEVICE_NODES = "/dev/bus/usb"

# Class, subclass and protocol of the interface adb talks to. Fastboot has another protocol.
_ADB_INTERFACE = ("ff", "42", "01")
_INTERFACE_FILES = ("bInterfaceClass", "bInterfaceSubClass", "bInterfaceProtocol")
_NO_SERIAL = "????????????"  # as adb writes it


class UsbFiles(Protocol):
    """The blocking calls this needs. `ToolTransport` makes them."""

    def list_directory(self, path: str) -> list[str]: ...

    def read_text(self, path: str) -> str: ...

    def denies_access(self, path: str) -> bool: ...


def blocked_devices(
    files: UsbFiles, sysfs: str = SYSFS_DEVICES, nodes: str = DEVICE_NODES
) -> tuple[AdbDeviceState, ...]:
    """The devices with an ADB interface whose node cannot be used, in the order of sysfs."""
    found: dict[str, AdbDeviceState] = {}
    for name in sorted(files.list_directory(sysfs)):
        # An interface is `<device>:<configuration>.<number>`.
        device, separator, _ = name.partition(":")
        if not separator or device in found or not _is_adb(files, f"{sysfs}/{name}"):
            continue
        folder = f"{sysfs}/{device}"
        bus = _number(files.read_text(f"{folder}/busnum"))
        address = _number(files.read_text(f"{folder}/devnum"))
        if bus is None or address is None:
            continue
        if files.denies_access(f"{nodes}/{bus:03d}/{address:03d}"):
            serial = files.read_text(f"{folder}/serial").strip() or _NO_SERIAL
            found[device] = AdbDeviceState(serial, NO_USB_ACCESS)
    return tuple(found.values())


def _is_adb(files: UsbFiles, interface: str) -> bool:
    codes = (files.read_text(f"{interface}/{name}").strip() for name in _INTERFACE_FILES)
    return tuple(codes) == _ADB_INTERFACE


def _number(text: str) -> int | None:
    value = text.strip()
    return int(value) if value.isascii() and value.isdigit() else None
