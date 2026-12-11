# SPDX-License-Identifier: Apache-2.0
"""What the answers of a device say about it (ADR-0033)."""

import re
from collections.abc import Mapping

from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.diagnostics import AdbDeviceState
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.hosts import is_loopback
from bombarda.domain.identity import DeviceId

# A value can span several lines and hold brackets: it ends at the `]` that closes the output or
# is followed by the next property.
_PROPERTY = re.compile(
    r"^\[(?P<key>[^\]\n]+)\]: \[(?P<value>.*?)\]$(?=\n\[[^\]\n]+\]: \[|\n*\Z)",
    re.MULTILINE | re.DOTALL,
)
_EMULATOR_SERIAL = re.compile(r"emulator-\d+")
# Wireless debugging, and the older mDNS name of adb over TCP.
_MDNS_SERIAL = re.compile(r"\._adb(-tls-connect)?\._tcp\.?$")
_VIRTUAL_HARDWARE = frozenset({"ranchu", "goldfish"})


def parse_getprop(output: str) -> dict[str, str]:
    """Read the `[key]: [value]` lines of `getprop`; other lines are ignored."""
    text = output.replace("\r\n", "\n")
    return {match["key"]: match["value"] for match in _PROPERTY.finditer(text)}


def parse_device_states(output: str) -> tuple[AdbDeviceState, ...]:
    """Read the answer of the server to `host:devices`: serial and state with a tab between.

    The state is kept whole: `no permissions (...); see [...]` holds spaces.
    """
    fields = (line.partition("\t") for line in output.splitlines())
    return tuple(
        AdbDeviceState(serial, state.strip()) for serial, tab, state in fields if tab and serial
    )


def device_link(serial: str) -> DeviceLink:
    if _EMULATOR_SERIAL.fullmatch(serial):
        return DeviceLink.LOCAL
    if _MDNS_SERIAL.search(serial):
        return DeviceLink.NETWORK
    host, _, port = serial.rpartition(":")
    if host and port.isdigit():
        return DeviceLink.LOCAL if is_loopback(host) else DeviceLink.NETWORK
    return DeviceLink.USB


def device_kind(properties: Mapping[str, str]) -> DeviceKind:
    qemu = "1" in (properties.get("ro.kernel.qemu"), properties.get("ro.boot.qemu"))
    if qemu or properties.get("ro.hardware") in _VIRTUAL_HARDWARE:
        return DeviceKind.VIRTUAL
    return DeviceKind.PHYSICAL


def is_rooted(probe: str) -> bool:
    """Read the output of the root probe: the uid of the shell, then where `su` is, if anywhere.

    Android before 6 ignores `id -u` and prints the whole identity.
    """
    lines = [line.strip() for line in probe.splitlines()]
    return any(
        line == "0" or line.startswith("uid=0(") or (line.startswith("/") and line.endswith("/su"))
        for line in lines
    )


def device_info(serial: str, properties: Mapping[str, str], rooted: bool) -> DeviceInfo:
    """Describe a device, or raise `InvariantViolation` when its answers do not allow it."""
    return DeviceInfo(
        id=DeviceId(serial),
        kind=device_kind(properties),
        link=device_link(serial),
        model=properties.get("ro.product.model") or properties.get("ro.product.device", ""),
        os_api_level=_api_level(properties.get("ro.build.version.sdk", "")),
        rooted=rooted,
        abis=_abis(properties),
    )


def _api_level(value: str) -> int:
    if not (value.isascii() and value.isdigit()):
        raise InvariantViolation(f"not an API level: {value!r}")
    return int(value)


def _abis(properties: Mapping[str, str]) -> tuple[str, ...]:
    """The supported ABIs, preferred first. Old builds have no list, only two properties."""
    listed = _distinct(properties.get("ro.product.cpu.abilist", "").split(","))
    return listed or _distinct(
        [properties.get("ro.product.cpu.abi", ""), properties.get("ro.product.cpu.abi2", "")]
    )


def _distinct(values: list[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(value.strip() for value in values if value.strip()))
