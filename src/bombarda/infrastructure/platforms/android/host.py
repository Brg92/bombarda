# SPDX-License-Identifier: Apache-2.0
"""What the emulator and the host say, parsed (ADR-0035)."""

import re

# An AVD name; anything else `emulator -list-avds` prints is a log line.
_AVD_NAME = re.compile(r"[A-Za-z0-9._-]+")
_SOCKET_LINK = re.compile(r"socket:\[(\d+)\]")
# 127.0.0.1 and 0.0.0.0 as /proc/net/tcp writes them on a little-endian host.
_LOOPBACK_REACHABLE = frozenset({"0100007F", "00000000"})
_LISTEN = "0A"


def parse_avd_list(output: str) -> tuple[str, ...]:
    """Read the output of `emulator -list-avds`, without the log lines some versions add."""
    lines = (line.strip() for line in output.splitlines())
    return tuple(dict.fromkeys(line for line in lines if _AVD_NAME.fullmatch(line)))


def parse_listeners(table: str) -> dict[int, frozenset[int]]:
    """The socket inodes listening on each port that `127.0.0.1` reaches, from /proc/net/tcp."""
    listeners: dict[int, set[int]] = {}
    for line in table.splitlines():
        fields = line.split()
        if len(fields) < 10 or fields[3] != _LISTEN:
            continue
        address, _, port = fields[1].partition(":")
        if address in _LOOPBACK_REACHABLE:
            listeners.setdefault(int(port, 16), set()).add(int(fields[9]))
    return {port: frozenset(inodes) for port, inodes in listeners.items()}


def socket_inodes(targets: list[str]) -> frozenset[int]:
    """The sockets among what the descriptors of a process point to."""
    matches = (_SOCKET_LINK.fullmatch(target) for target in targets)
    return frozenset(int(match[1]) for match in matches if match)
