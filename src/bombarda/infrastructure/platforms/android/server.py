# SPDX-License-Identifier: Apache-2.0
"""Make sure the adb server answers before it is used (ADR-0033)."""

import asyncio
from typing import Protocol

from bombarda.domain.errors import PortError
from bombarda.infrastructure.platforms.android.detection import is_loopback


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
        await asyncio.to_thread(transport.start_server, adb)
    except PortError as error:
        raise PortError(f"{failure}: {advice} ({error})") from error
