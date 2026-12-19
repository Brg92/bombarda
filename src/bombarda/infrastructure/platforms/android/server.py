# SPDX-License-Identifier: Apache-2.0
"""Where the adb server is expected, and making sure it answers before it is used (ADR-0033).

This module imports no `adbutils`: the port is checked before that library is loaded (ADR-0042).
"""

import asyncio
from collections.abc import Mapping
from typing import Protocol

from bombarda.domain.errors import PortError
from bombarda.domain.hosts import is_loopback
from bombarda.infrastructure.platforms.android.transport.process import run_blocking

PORT_VARIABLE = "ANDROID_ADB_SERVER_PORT"


def port_problem(environ: Mapping[str, str]) -> str:
    """Why the port variable of `environ` names no port, or an empty string (ADR-0042).

    Unset is fine, blank is not.
    """
    value = environ.get(PORT_VARIABLE)
    if value is None:
        return ""
    try:
        valid = 1 <= int(value) <= 65535
    except ValueError:
        valid = False
    return "" if valid else f"{PORT_VARIABLE} is not a port number: {value[:20]!r}"


class AdbServer(Protocol):
    """The blocking calls this needs. `AdbTransport` makes them."""

    @property
    def server_host(self) -> str: ...

    @property
    def server_port(self) -> int: ...

    def server_answers(self) -> bool: ...

    def system_adb(self) -> str | None: ...

    def start_server(self, adb: str) -> None: ...


async def ensure_server(transport: AdbServer) -> None:
    """Make sure the adb server answers, starting it only with the `adb` of the system."""
    if await asyncio.to_thread(transport.server_answers):
        return
    host, port = transport.server_host, transport.server_port
    failure = f"no adb server answers at {host}:{port}"
    advice = "install the Android platform-tools or run `bombarda doctor`"
    adb = None
    if is_loopback(host):
        adb = await asyncio.to_thread(transport.system_adb)
    if adb is None:
        raise PortError(f"{failure}: {advice}")
    try:
        await run_blocking(transport.start_server, adb)
    except PortError as error:
        raise PortError(f"{failure}: {advice} ({error})") from error
