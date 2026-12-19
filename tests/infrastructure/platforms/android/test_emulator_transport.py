# SPDX-License-Identifier: Apache-2.0
"""`EmulatorTransport` against real sockets and small shell scripts, without an emulator."""

import asyncio
import os
import signal
import socket
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from bombarda.domain.errors import PortError
from bombarda.infrastructure.platforms.android.host import (
    parent_pid,
    parse_listeners,
    socket_inodes,
)
from bombarda.infrastructure.platforms.android.transport import emulator as emulator_module
from bombarda.infrastructure.platforms.android.transport import process
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from bombarda.infrastructure.platforms.android.transport.emulator import EmulatorTransport
from bombarda.infrastructure.platforms.android.transport.process import run_blocking


def _script(path: Path, body: str) -> str:
    path.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    path.chmod(0o755)
    return str(path)


def test_a_listening_port_is_busy_and_belongs_to_its_process() -> None:
    transport = EmulatorTransport()
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]

        assert not transport.port_is_free(port)
        mine = socket_inodes(transport.open_files(os.getpid()))
        assert parse_listeners(transport.tcp_table(), transport.tcp6_table())[port] & mine

    assert transport.port_is_free(port)


def test_a_host_without_ipv6_has_an_empty_tcp6_table(monkeypatch: pytest.MonkeyPatch) -> None:
    real = Path.read_text

    def read_text(path: Path, *args: Any, **kwargs: Any) -> str:
        if path == Path("/proc/net/tcp6"):
            raise FileNotFoundError(path)
        return real(path, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)

    assert EmulatorTransport().tcp6_table() == ""


def test_the_tcp6_table_is_read_when_there_is_one() -> None:
    if not Path("/proc/net/tcp6").exists():
        pytest.skip("this host has no IPv6")

    assert EmulatorTransport().tcp6_table().startswith("  sl")


def test_a_process_that_is_gone_has_no_open_files() -> None:
    assert EmulatorTransport().open_files(2**30) == []


def test_runs_the_emulator_with_its_output_in_the_log(tmp_path: Path) -> None:
    transport = EmulatorTransport()
    emulator = _script(tmp_path / "emulator", 'echo "args $*"; echo broken >&2; exit 3')
    directory = transport.new_log_directory()
    log = directory / "emulator.log"

    process = transport.launch([emulator, "-avd", "Pixel"], log)

    assert process.wait(10) == 3
    assert process.poll() == 3
    assert transport.read_tail(log, 4096) == "args -avd Pixel\nbroken\n"
    assert transport.read_tail(log, 7) == "broken\n"
    transport.remove_directory(directory)
    assert not directory.exists()
    assert transport.read_tail(log, 4096) == ""


@pytest.mark.parametrize("end", ["terminate", "kill"])
def test_ends_a_running_process(tmp_path: Path, end: str) -> None:
    transport = EmulatorTransport()
    emulator = _script(tmp_path / "emulator", "exec sleep 60")
    process = transport.launch([emulator], tmp_path / "log")
    try:
        assert process.wait(0) is None
        assert os.getpgid(process.pid) == process.pid  # out of reach of the terminal's Ctrl+C
        getattr(process, end)()
        assert process.wait(10) is not None
    finally:
        process.kill()
        process.wait(10)


def test_lists_avds_and_finds_the_binary(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    transport = EmulatorTransport()
    emulator = _script(tmp_path / "emulator", "echo Pixel")
    monkeypatch.setenv("PATH", str(tmp_path))

    assert transport.list_avds(emulator) == "Pixel\n"
    assert transport.which_emulator() == os.path.realpath(emulator)
    assert transport.is_executable(emulator)
    assert not transport.is_executable(str(tmp_path))
    monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
    assert transport.which_emulator() is None


@pytest.mark.parametrize("body", ["exit 1", "kill -9 $$"])
def test_a_command_that_fails_is_a_port_error(tmp_path: Path, body: str) -> None:
    transport = EmulatorTransport()
    broken = _script(tmp_path / "broken", body)

    with pytest.raises(PortError, match="AVDs could not be listed"):
        transport.list_avds(broken)
    with pytest.raises(PortError, match="emu kill failed"):
        transport.kill_emulator(broken, 5037, "emulator-5554")
    with pytest.raises(PortError, match="could not be started"):
        transport.launch([str(tmp_path / "missing")], tmp_path / "log")


def test_sends_emu_kill_to_the_chosen_server_and_serial(tmp_path: Path) -> None:
    arguments = tmp_path / "arguments"
    adb = _script(tmp_path / "adb", f'echo "$*" > "{arguments}"')

    EmulatorTransport().kill_emulator(adb, 5038, "emulator-5556")

    assert arguments.read_text(encoding="utf-8") == "-P 5038 -s emulator-5556 emu kill\n"


def test_tells_a_missing_kvm_from_one_it_cannot_use(tmp_path: Path) -> None:
    device = tmp_path / "kvm"

    assert not EmulatorTransport(device).kvm_exists()
    device.touch()
    assert EmulatorTransport(device).kvm_exists()
    assert EmulatorTransport(device).kvm_accessible()


def test_reads_the_parent_and_the_arguments_of_a_process() -> None:
    transport = EmulatorTransport()

    assert parent_pid(transport.process_status(os.getpid())) == os.getppid()
    assert transport.command_line(os.getpid())[0]


def test_a_process_that_is_gone_has_neither() -> None:
    transport = EmulatorTransport()

    assert transport.process_status(0) == ""
    assert transport.command_line(0) == []


def _written(path: Path) -> list[int]:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        found = path.read_text().split() if path.exists() else []
        if found:
            return [int(pid) for pid in found]
        time.sleep(0.01)
    raise AssertionError(f"{path.name} was not written")


def _gone(pid: int) -> bool:
    """Whether the process has ended; a zombie of another parent counts as ended."""
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        try:
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            return True
        if state == "Z":
            return True
        time.sleep(0.01)
    return False


def test_a_listing_that_takes_too_long_is_a_port_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(emulator_module, "_LIST_TIMEOUT_SECONDS", 0.3)
    slow = _script(tmp_path / "emulator", "sleep 30")

    with pytest.raises(PortError, match=r"could not be listed: .*timed out after 0\.3 seconds"):
        EmulatorTransport().list_avds(slow)


@pytest.mark.asyncio
@pytest.mark.parametrize("call", ["list_avds", "kill_emulator"])
async def test_cancelling_a_helper_program_ends_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, call: str
) -> None:
    monkeypatch.setattr(process, "GRACE_SECONDS", 0.2)
    pid = tmp_path / "pid"
    tool = _script(tmp_path / "tool", f'echo $$ > "{pid}"; exec sleep 60')
    transport = EmulatorTransport()
    task = asyncio.ensure_future(
        run_blocking(transport.list_avds, tool)
        if call == "list_avds"
        else run_blocking(transport.kill_emulator, tool, 5037, "emulator-5554")
    )
    (leader,) = await asyncio.to_thread(_written, pid)

    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task

    assert not await asyncio.to_thread(Path(f"/proc/{leader}").exists)


@pytest.mark.asyncio
async def test_cancelling_start_server_ends_the_client_and_leaves_the_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(process, "GRACE_SECONDS", 0.2)
    pids = tmp_path / "pids"
    # Like adb: the client forks the server into a session of its own, then it hangs.
    client = tmp_path / "adb"
    client.write_text(
        f"#!{sys.executable}\n"
        "import os, subprocess, sys, time\n"
        "server = subprocess.Popen(['sleep', '60'], start_new_session=True)\n"
        f"open({str(pids)!r}, 'w').write(str(os.getpid()) + ' ' + str(server.pid))\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    client.chmod(0o755)
    task = asyncio.ensure_future(run_blocking(AdbTransport().start_server, str(client)))
    server = None
    try:
        leader, server = await asyncio.to_thread(_written_pair, pids)

        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

        assert await asyncio.to_thread(_gone, leader)
        assert not await asyncio.to_thread(_gone_now, server)
    finally:
        if server is not None:
            os.kill(server, signal.SIGKILL)


def _written_pair(path: Path) -> list[int]:
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline:
        found = path.read_text().split() if path.exists() else []
        if len(found) == 2:
            return [int(pid) for pid in found]
        time.sleep(0.01)
    raise AssertionError(f"{path.name} was not written")


def _gone_now(pid: int) -> bool:
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] == "Z"
    except OSError:
        return True
