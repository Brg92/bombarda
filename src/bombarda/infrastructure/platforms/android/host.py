# SPDX-License-Identifier: Apache-2.0
"""What the emulator and the host say, parsed (ADR-0035, ADR-0039)."""

import ipaddress
import re
import sys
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
_LISTEN = "0A"
_WORD = 8  # hex digits of the 32-bit words /proc/net/tcp and /proc/net/tcp6 write addresses in


def parse_avd_list(output: str) -> tuple[str, ...]:
    """Read the output of `emulator -list-avds`, without the log lines some versions add."""
    lines = (line.strip() for line in output.splitlines())
    return tuple(dict.fromkeys(line for line in lines if _AVD_NAME.fullmatch(line)))


def parse_listeners(tcp: str, tcp6: str = "") -> dict[int, frozenset[int]]:
    """The socket inodes listening on each port that loopback reaches, from /proc/net/tcp*.

    `tcp` is /proc/net/tcp and `tcp6` is /proc/net/tcp6, which is empty when the host has no
    IPv6. A row counts when it is a listener on any address of `127.0.0.0/8`, on `::1`, on an
    IPv4-mapped loopback address, or on the unspecified address (`0.0.0.0`, `::`); a row that
    cannot be read is skipped.
    """
    listeners: dict[int, set[int]] = {}
    for line in (*tcp.splitlines(), *tcp6.splitlines()):
        fields = line.split()
        if len(fields) < 10 or fields[3] != _LISTEN:
            continue
        host, _, port = fields[1].partition(":")
        try:
            reached = _reaches_loopback(_address(host))
            number, inode = int(port, 16), int(fields[9])
        except ValueError:
            continue
        if reached:
            listeners.setdefault(number, set()).add(inode)
    return {port: frozenset(inodes) for port, inodes in listeners.items()}


def _address(text: str) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    """An address as the kernel writes it: 32-bit words, each in the byte order of the host."""
    if len(text) not in (_WORD, 4 * _WORD):
        raise ValueError(f"not an address: {text!r}")
    words = [text[start : start + _WORD] for start in range(0, len(text), _WORD)]
    raw = b"".join(int(word, 16).to_bytes(4, sys.byteorder) for word in words)
    return ipaddress.ip_address(raw)


def _reaches_loopback(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_loopback or address.is_unspecified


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


# The options of CPython that take an argument: the rest of their own word, else the next word.
_ARGUMENT_OPTIONS = "cmWX"
_LONG_ARGUMENT_OPTIONS = frozenset({"--check-hash-based-pycs"})


def is_bombarda_command(arguments: Sequence[str]) -> bool:
    """Whether a command line is a Bombarda process: its script, or `python -m bombarda`.

    The options of `python` are read as it reads them: a word of flags such as `-Bm` or `-IW`
    ends in the option that takes an argument, which is the rest of that word (`-Wignore`) or
    the next word (`-W ignore`). `-c` and `-` (standard input) run no Bombarda.
    """
    if not arguments:
        return False
    program = PurePosixPath(arguments[0]).name
    if not program.startswith("python"):
        return program == "bombarda"
    rest = iter(arguments[1:])
    for argument in rest:
        if argument == "--":
            return _is_script(next(rest, ""))
        if argument == "-":
            return False
        if argument.startswith("--"):
            if argument in _LONG_ARGUMENT_OPTIONS:
                next(rest, None)
            continue
        if not argument.startswith("-"):
            return _is_script(argument)
        for position, flag in enumerate(argument[1:], start=2):
            if flag in _ARGUMENT_OPTIONS:
                value = argument[position:] or next(rest, "")
                if flag == "m":
                    return value.partition(".")[0] == "bombarda"
                if flag == "c":
                    return False
                break  # `-W` or `-X`: what it took is not a flag
    return False


def _is_script(argument: str) -> bool:
    return PurePosixPath(argument).name == "bombarda"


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
