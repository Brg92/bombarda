# SPDX-License-Identifier: Apache-2.0
"""What the emulator and the host say, parsed (ADR-0035, ADR-0039)."""

import re
from collections.abc import Mapping, Sequence
from pathlib import PurePosixPath

# The console ports of `-port`; adb uses the next, odd one.
CONSOLE_PORTS = range(5554, 5683, 2)
# The file that takes the output of an emulator Bombarda starts, in a directory of its own.
LOG_NAME = "emulator.log"
# What `/proc/<pid>/fd` appends to a file that has been removed.
_DELETED = " (deleted)"

# An AVD name; anything else `emulator -list-avds` prints is a log line.
_AVD_NAME = re.compile(r"[A-Za-z0-9._-]+")
_PARENT = re.compile(r"^PPid:\s+(\d+)$", re.MULTILINE)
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


def is_emulator_process(name: str) -> bool:
    """Whether a process name is the emulator's: its launcher, or the machine it becomes."""
    return name.startswith(("emulator", "qemu-system"))


def parent_pid(status: str) -> int | None:
    """The parent in `/proc/<pid>/status`, if the process has one."""
    match = _PARENT.search(status)
    return int(match[1]) or None if match else None


def is_bombarda_command(arguments: Sequence[str]) -> bool:
    """Whether a command line is a Bombarda process: its script, or `python -m bombarda`."""
    if not arguments:
        return False
    program = PurePosixPath(arguments[0]).name
    if not program.startswith("python"):
        return program == "bombarda"
    rest = iter(arguments[1:])
    for argument in rest:
        if argument == "-m":
            return next(rest, "").partition(".")[0] == "bombarda"
        if not argument.startswith("-"):
            return PurePosixPath(argument).name == "bombarda"
    return False


def log_directory(targets: list[str], prefix: str) -> str | None:
    """The directory of Bombarda's emulator log among what a process has open, if any."""
    for target in targets:
        path = PurePosixPath(target.removesuffix(_DELETED))
        if path.name == LOG_NAME and path.parent.name.startswith(prefix):
            return str(path.parent)
    return None


def console_port(listeners: Mapping[int, frozenset[int]], inodes: frozenset[int]) -> int | None:
    """The console port of an emulator among the ports its sockets listen on.

    The one whose adb port it holds too, when there is such a pair.
    """
    held = {port for port, owners in listeners.items() if owners & inodes}
    consoles = [port for port in CONSOLE_PORTS if port in held]
    return next((port for port in consoles if port + 1 in held), next(iter(consoles), None))
