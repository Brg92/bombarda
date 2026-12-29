# SPDX-License-Identifier: Apache-2.0
"""The transport against a fake adb server: no device and no `adb` needed.

Every test fails if `adbutils` looks for an `adb` binary of its own (ADR-0031, ADR-0033).
"""

import asyncio
import gc
import shlex
import socket
import socketserver
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from bombarda.domain.errors import DeviceUnavailable, InstallFailed, PortError
from bombarda.infrastructure.platforms.android.transport import adb as adb_module
from bombarda.infrastructure.platforms.android.transport import process
from bombarda.infrastructure.platforms.android.transport.adb import (
    PACKAGE_VERSIONS,
    ROOT_PROBE,
    THIRD_PARTY_PACKAGES,
    AdbTransport,
    ListedDevice,
    intent_command,
)
from bombarda.infrastructure.platforms.android.transport.process import run_blocking
from tests.fakes.embedded_adb import forbid_embedded_adb

pytestmark = [
    # `adbutils` leaves the socket of a failed connection to the garbage collector.
    pytest.mark.filterwarnings("ignore::ResourceWarning"),
    pytest.mark.filterwarnings("ignore::pytest.PytestUnraisableExceptionWarning"),
]


@pytest.fixture(autouse=True)
def no_embedded_adb(monkeypatch: pytest.MonkeyPatch) -> None:
    forbid_embedded_adb(monkeypatch)


@pytest.fixture(autouse=True)
def collect_leaked_sockets() -> Iterator[None]:
    """Collect them while the filters above apply, not at the end of the run."""
    yield
    gc.collect()


class FakeAdbServer(socketserver.ThreadingTCPServer):
    """Speaks the little of the server protocol that the transport uses."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.devices = "SERIAL1\tdevice\nSERIAL2\tunauthorized\n"
        self.outputs = {
            "getprop": "[ro.build.version.sdk]: [29]\n",
            ROOT_PROBE: "2000\n",
            THIRD_PARTY_PACKAGES: "package:com.example.app\n",
            PACKAGE_VERSIONS: "  Package [com.example.app] (1a2b3c):\n",
        }
        self.commands: list[str] = []
        self.refuse_listing = False
        self.silent = threading.Event()  # set: requests are read and never answered
        self.release = threading.Event()  # set: silent handlers return

    @property
    def port(self) -> int:
        return self.server_address[1]


class _Handler(socketserver.BaseRequestHandler):
    server: FakeAdbServer  # pyright: ignore[reportIncompatibleVariableOverride]

    def handle(self) -> None:
        command = self._read()
        if not command:
            return
        if self.server.silent.is_set():
            self.server.release.wait(timeout=5)
        elif command == "host:version":
            self._okay(_block("0029"))
        elif command == "host:devices":
            if self.server.refuse_listing:
                self._fail("not today")
            else:
                self._okay(_block(self.server.devices))
        elif command == "host:tport:serial:SERIAL1":
            self._okay(bytes(8))
            shell = self._read().removeprefix("shell:")
            self.server.commands.append(shell)
            self._okay(self.server.outputs[shell].encode())
        else:
            self._fail("device 'GONE' not found")

    def _read(self) -> str:
        length = self.request.recv(4)
        return self.request.recv(int(length, 16)).decode() if length else ""

    def _okay(self, payload: bytes) -> None:
        self.request.sendall(b"OKAY" + payload)

    def _fail(self, message: str) -> None:
        self.request.sendall(b"FAIL" + _block(message))


def _block(text: str) -> bytes:
    data = text.encode()
    return f"{len(data):04x}".encode() + data


@pytest.fixture
def server() -> Iterator[FakeAdbServer]:
    with FakeAdbServer() as fake:
        thread = threading.Thread(target=fake.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield fake
        finally:
            fake.release.set()
            fake.shutdown()
            thread.join()


def _transport(server: FakeAdbServer, timeout: float = 5.0) -> AdbTransport:
    return AdbTransport("127.0.0.1", server.port, timeout)


def _refused_request(transport: AdbTransport, kind: str, path: Path) -> None:
    match kind:
        case "shell":
            transport.getprop("GONE")
        case "sync":
            transport.pull("GONE", "/data/app/base.apk", path)
        case _:
            transport.devices_text()


def _closed_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_reads_the_server_address_of_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANDROID_ADB_SERVER_HOST", "192.0.2.1")
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", "5555")

    transport = AdbTransport()

    assert (transport.server_host, transport.server_port) == ("192.0.2.1", 5555)


def test_lists_every_device_with_its_state(server: FakeAdbServer) -> None:
    assert _transport(server).list_devices() == [
        ListedDevice("SERIAL1", "device"),
        ListedDevice("SERIAL2", "unauthorized"),
    ]


def test_returns_the_answer_to_the_device_list_as_it_is(server: FakeAdbServer) -> None:
    server.devices = "SERIAL1\tno permissions (udev); see [x]\nSERIAL2\toffline\n"

    assert _transport(server).devices_text() == server.devices


def test_a_refused_device_list_is_a_port_error(server: FakeAdbServer) -> None:
    server.refuse_listing = True

    with pytest.raises(PortError, match="not today") as refused:
        _transport(server).devices_text()

    assert not isinstance(refused.value, DeviceUnavailable)


def test_a_device_list_that_does_not_come_in_time_is_unavailable(server: FakeAdbServer) -> None:
    server.silent.set()

    with pytest.raises(DeviceUnavailable, match="timed out"):
        _transport(server, timeout=0.1).devices_text()


def test_returns_the_output_of_getprop_and_of_the_root_probe(server: FakeAdbServer) -> None:
    transport = _transport(server)

    assert transport.getprop("SERIAL1") == "[ro.build.version.sdk]: [29]"
    assert transport.root_probe("SERIAL1") == "2000"
    assert server.commands == ["getprop", "id -u; command -v su"]


def test_returns_the_output_of_the_package_listing_commands(server: FakeAdbServer) -> None:
    transport = _transport(server)

    assert transport.third_party_packages("SERIAL1") == "package:com.example.app"
    assert transport.package_versions("SERIAL1") == "  Package [com.example.app] (1a2b3c):"
    assert server.commands == [
        # By number: `--user current` lists nothing on Android 10.
        'pm list packages -3 --user "$(am get-current-user)"',
        r"dumpsys package packages | grep -E "
        r"'^  Package \[|^    versionCode=|^    versionName=|^Hidden system packages:'",
    ]


def test_an_unknown_device_is_unavailable(server: FakeAdbServer) -> None:
    with pytest.raises(DeviceUnavailable, match="not found"):
        _transport(server).getprop("GONE")


@pytest.mark.parametrize("request_kind", ["shell", "sync", "host"])
def test_a_refused_request_leaves_no_socket_open(
    server: FakeAdbServer,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    request_kind: str,
) -> None:
    server.refuse_listing = True
    opened: list[socket.socket] = []
    # Held here, so that the garbage collector cannot close them first.
    monkeypatch.setattr(adb_module, "watch_socket", opened.append)

    with pytest.raises(PortError):
        _refused_request(_transport(server), request_kind, tmp_path / "file")

    assert opened
    assert [connection.fileno() for connection in opened] == [-1] * len(opened)


def test_a_refused_listing_is_a_port_error(server: FakeAdbServer) -> None:
    server.refuse_listing = True

    with pytest.raises(PortError, match="not today") as refused:
        _transport(server).list_devices()

    assert not isinstance(refused.value, DeviceUnavailable)


def test_a_server_that_does_not_reply_in_time_makes_the_device_unavailable(
    server: FakeAdbServer,
) -> None:
    server.silent.set()
    transport = _transport(server, timeout=0.1)

    with pytest.raises(DeviceUnavailable):
        transport.list_devices()
    with pytest.raises(DeviceUnavailable):
        transport.getprop("SERIAL1")


def test_knows_whether_the_server_answers(server: FakeAdbServer) -> None:
    assert _transport(server).server_answers()
    assert not AdbTransport("127.0.0.1", _closed_port()).server_answers()


def test_never_starts_a_server_when_none_answers() -> None:
    transport = AdbTransport("127.0.0.1", _closed_port())

    with pytest.raises(PortError):
        transport.list_devices()
    with pytest.raises(PortError):
        transport.devices_text()
    with pytest.raises(PortError) as unreachable:
        transport.getprop("SERIAL1")

    assert not isinstance(unreachable.value, DeviceUnavailable)


def _script(path: Path, body: str) -> str:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def test_starts_the_server_with_the_given_adb(tmp_path: Path) -> None:
    arguments = tmp_path / "arguments"
    adb = _script(tmp_path / "adb", f'echo "$@" > "{arguments}"')

    AdbTransport("127.0.0.1", 5999).start_server(adb)

    assert arguments.read_text(encoding="utf-8") == "-P 5999 start-server\n"


@pytest.mark.parametrize("body", ["exit 1", None])
def test_an_adb_that_does_not_work_is_a_port_error(tmp_path: Path, body: str | None) -> None:
    adb = str(tmp_path / "absent") if body is None else _script(tmp_path / "adb", body)

    with pytest.raises(PortError, match="could not be started"):
        AdbTransport().start_server(adb)


def test_finds_the_adb_of_the_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert AdbTransport().system_adb() is None

    adb = _script(tmp_path / "adb", "exit 0")

    assert AdbTransport().system_adb() == adb


def _written(path: Path) -> None:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and not (path.exists() and path.read_text().strip()):
        time.sleep(0.01)


def _exists(pid_file: Path) -> bool:
    """Whether the process whose id the file holds is still there, a zombie included."""
    return Path(f"/proc/{int(pid_file.read_text())}").exists()


def test_installs_the_files_with_the_given_adb_and_returns_what_it_printed(tmp_path: Path) -> None:
    arguments = tmp_path / "arguments"
    adb = _script(
        tmp_path / "adb", f'echo "$@" > "{arguments}"; echo Success; echo warning >&2; exit 4'
    )
    files = [tmp_path / "base.apk", tmp_path / "split.apk"]

    code, output = AdbTransport("127.0.0.1", 5999).install_multiple(adb, "abc", files, 10)

    assert (code, output) == (4, "Success\nwarning\n")
    expected = f"-H 127.0.0.1 -P 5999 -s abc install-multiple -r {files[0]} {files[1]}\n"
    assert arguments.read_text(encoding="utf-8") == expected


def test_an_install_that_takes_too_long_fails_and_ends_adb(tmp_path: Path) -> None:
    pid = tmp_path / "pid"
    adb = _script(tmp_path / "adb", f'echo $$ > "{pid}"; exec sleep 30')

    with pytest.raises(InstallFailed, match="did not finish installing within 1 s"):
        AdbTransport().install_multiple(adb, "abc", [], 1)

    assert not _exists(pid)


def test_an_adb_that_cannot_be_run_fails_the_install(tmp_path: Path) -> None:
    with pytest.raises(InstallFailed, match="adb could not be run"):
        AdbTransport().install_multiple(str(tmp_path / "absent"), "abc", [], 10)


@pytest.mark.asyncio
async def test_cancelling_an_install_ends_adb_before_the_cancellation_goes_on(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process, "GRACE_SECONDS", 0.2)
    pid = tmp_path / "pid"
    adb = _script(tmp_path / "adb", f'echo $$ > "{pid}"; exec sleep 60')
    task = asyncio.ensure_future(run_blocking(AdbTransport().install_multiple, adb, "abc", [], 600))
    await asyncio.to_thread(_written, pid)

    started = time.monotonic()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert time.monotonic() - started < 2
    assert not _exists(pid)


def test_sends_an_intent_with_every_argument_quoted_under_a_kill_timeout(
    server: FakeAdbServer,
) -> None:
    arguments = ("start", "-n", "a/.B", "--es", "k", "$(touch /data/local/tmp/x); 'q'")
    server.outputs[intent_command(arguments)] = "Starting: Intent { }\n"

    answer = _transport(server).send_intent("SERIAL1", arguments)

    assert answer == "Starting: Intent { }"
    (sent,) = server.commands
    assert sent.startswith("timeout -s KILL 10 cmd activity start ")
    assert shlex.split(sent) == ["timeout", "-s", "KILL", "10", "cmd", "activity", *arguments]


def test_an_intent_that_gets_no_answer_in_time_has_no_answer(
    server: FakeAdbServer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(adb_module, "_INTENT_ANSWER_SECONDS", 0.1)
    server.silent.set()

    assert _transport(server, timeout=0.1).send_intent("SERIAL1", ("start",)) is None


def test_an_intent_for_a_device_that_is_gone_is_unavailable(server: FakeAdbServer) -> None:
    with pytest.raises(DeviceUnavailable, match="not found"):
        _transport(server).send_intent("GONE", ("start",))
