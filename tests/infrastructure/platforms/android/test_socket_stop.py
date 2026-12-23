# SPDX-License-Identifier: Apache-2.0
"""A cancelled adb call does not wait for its socket (ADR-0058 d).

The adb server here is a socket of this host that accepts a connection and, unless it is given
an answer, never says anything.
"""

import asyncio
import contextlib
import socket
import threading
import time
from collections.abc import Callable, Generator
from typing import Any

import pytest

from bombarda.domain.commands import SendIntentCommand
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.intent import IntentSpec
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from bombarda.infrastructure.platforms.android.transport.process import (
    ProgramStopped,
    check_not_stopped,
    run_blocking,
    watch_socket,
)

_TIMEOUT = 30.0  # of the socket: far above what a stop may take
_BOUND = 2.0
_SERIAL = "emulator-5554"


class _Server:
    def __init__(self, reply: bytes = b"") -> None:
        self._reply = reply
        self._listener = socket.create_server(("127.0.0.1", 0))
        self.port: int = self._listener.getsockname()[1]
        self._accepted: list[socket.socket] = []
        self.heard = threading.Event()
        self._thread = threading.Thread(target=self._serve)
        self._thread.start()

    def _serve(self) -> None:
        readers: list[threading.Thread] = []
        while True:
            try:
                connection, _ = self._listener.accept()
            except OSError:
                break
            self._accepted.append(connection)
            readers.append(threading.Thread(target=self._read, args=(connection,)))
            readers[-1].start()
        for reader in readers:
            reader.join(_BOUND)

    def _read(self, connection: socket.socket) -> None:
        connection.settimeout(_TIMEOUT)
        with contextlib.suppress(OSError):
            if connection.recv(4096):
                self.heard.set()
                if self._reply:
                    connection.sendall(self._reply)
                    connection.shutdown(socket.SHUT_WR)

    def close(self) -> None:
        for connection in self._accepted:
            with contextlib.suppress(OSError):
                connection.shutdown(socket.SHUT_RDWR)
            connection.close()
        self._listener.shutdown(socket.SHUT_RDWR)
        self._listener.close()
        self._thread.join(_BOUND)


@pytest.fixture
def silent() -> Generator[_Server]:
    server = _Server()
    yield server
    server.close()


def _transport(server: _Server) -> AdbTransport:
    return AdbTransport("127.0.0.1", server.port, timeout=_TIMEOUT)


def _cancel_once_heard(server: _Server, call: Callable[[], Any]) -> float:
    """Cancel `call` while it waits for the server; the seconds until the loop has closed."""
    stopped_at = 0.0

    async def main() -> None:
        nonlocal stopped_at
        task = asyncio.ensure_future(call())
        assert await asyncio.to_thread(server.heard.wait, _BOUND)
        stopped_at = time.monotonic()
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())  # joins the threads of the executor
    return time.monotonic() - stopped_at


def test_a_cancelled_call_ends_at_once_and_leaves_no_thread(silent: _Server) -> None:
    transport = _transport(silent)
    took = _cancel_once_heard(silent, lambda: run_blocking(transport.devices_text))

    assert took < _BOUND
    workers = [thread for thread in threading.enumerate() if thread.name.startswith("asyncio_")]
    assert workers == []


def test_a_cancelled_intent_of_the_driver_ends_at_once(silent: _Server) -> None:
    driver = AndroidDriver(_transport(silent))
    package = PackageName("com.example.app")
    command = SendIntentCommand(IntentSpec(action="android.intent.action.VIEW"))

    took = _cancel_once_heard(
        silent, lambda: driver.execute(DeviceId(_SERIAL), package, command, {})
    )

    assert took < _BOUND


def test_a_call_that_is_answered_still_works() -> None:
    server = _Server(reply=b"OKAY0016emulator-5554\tdevice\n")
    try:
        answer = asyncio.run(run_blocking(_transport(server).devices_text))
    finally:
        server.close()

    assert answer == f"{_SERIAL}\tdevice\n"


def test_no_connection_is_opened_after_a_stop(silent: _Server) -> None:
    refused: list[BaseException] = []
    release = threading.Event()
    transport = _transport(silent)

    def call() -> None:
        release.wait(_BOUND)
        ours, theirs = socket.socketpair()
        with ours, theirs:
            for attempt in (check_not_stopped, transport.devices_text, lambda: watch_socket(ours)):
                try:
                    attempt()
                except ProgramStopped as error:
                    refused.append(error)

    async def main() -> None:
        task = asyncio.ensure_future(run_blocking(call))
        await asyncio.sleep(0)
        task.cancel()
        await asyncio.sleep(0)
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(main())

    assert len(refused) == 3
