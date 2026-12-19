# SPDX-License-Identifier: Apache-2.0
"""How `AndroidEmulatorLauncher` chooses, boots and stops an emulator (ADR-0035)."""

import asyncio
from collections.abc import Mapping

import pytest

from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.emulator import (
    AndroidEmulatorLauncher,
    EmulatorTimeouts,
)
from tests.contracts.emulator_launcher import EmulatorLauncherContract, EmulatorLauncherHarness
from tests.fakes.adb_transport import FakeAdbDevice
from tests.fakes.emulator_host import (
    BINARY,
    SDK,
    Behaviour,
    FakeEmulatorAdb,
    FakeEmulatorHost,
)

pytestmark = pytest.mark.asyncio

ENVIRON = {"ANDROID_HOME": SDK}
TIMEOUTS = EmulatorTimeouts(boot=30.0, poll=1.0)


def _launcher(
    host: FakeEmulatorHost,
    environ: Mapping[str, str] = ENVIRON,
    adb: FakeEmulatorAdb | None = None,
    extra_options: tuple[str, ...] = (),
    configured_avd: str | None = None,
) -> AndroidEmulatorLauncher:
    return AndroidEmulatorLauncher(
        adb or FakeEmulatorAdb(host),
        host,
        environ,
        configured_avd=configured_avd,
        timeouts=TIMEOUTS,
        extra_options=extra_options,
        clock=host.clock,
        sleep=host.sleep,
    )


def _option(command: list[str], name: str) -> str:
    return command[command.index(name) + 1]


# Starting and booting


async def test_starts_the_only_avd_headless_and_read_only() -> None:
    host = FakeEmulatorHost()

    emulator = await _launcher(host).start()

    [command] = host.commands
    assert command == [
        BINARY,
        "-avd",
        "Pixel_API_36",
        "-no-window",
        "-no-audio",
        "-no-boot-anim",
        "-read-only",
        "-no-snapshot",
        "-gpu",
        "software",
        "-port",
        "5554",
    ]
    assert emulator.device == DeviceId("emulator-5554")
    assert not host.removed


async def test_passes_extra_options_to_the_emulator() -> None:
    host = FakeEmulatorHost()

    await _launcher(host, extra_options=("-http-proxy", "127.0.0.1:8080")).start()

    assert host.commands[0][-2:] == ["-http-proxy", "127.0.0.1:8080"]


async def test_returns_only_once_the_boot_has_completed() -> None:
    host = FakeEmulatorHost(Behaviour(device_after=2, boot_after=7))

    await _launcher(host).start()

    assert host.now == 7


async def test_waits_while_the_device_does_not_answer() -> None:
    class Slow(FakeEmulatorAdb):
        refusals = 3

        def getprop(self, serial: str) -> str:
            if self.refusals:
                self.refusals -= 1
                raise DeviceUnavailable("closed")
            return super().getprop(serial)

    host = FakeEmulatorHost()
    adb = Slow(host)

    await _launcher(host, adb=adb).start()

    assert adb.refusals == 0


async def test_an_emulator_that_exits_fails_at_once_with_its_last_lines() -> None:
    host = FakeEmulatorHost(Behaviour(exits_after=3, exit_code=7))

    with pytest.raises(DeviceUnavailable) as raised:
        await _launcher(host).start()

    message = str(raised.value)
    assert "exited with code 7" in message
    assert "/logs/0/emulator.log" in message
    assert message.endswith("ERROR | it broke")
    assert "line 0" not in message
    assert host.now == 3
    assert len(host.processes) == 1
    assert not host.removed  # the log is kept
    assert not host.emu_kills


async def test_the_lines_of_a_failed_emulator_log_cannot_move_the_cursor() -> None:
    log = "start\n\x1b[2J\x1b[31mred\nEND\x00\u202eevil\nlast\n"
    host = FakeEmulatorHost(Behaviour(exits_after=3, log=log))

    with pytest.raises(DeviceUnavailable) as raised:
        await _launcher(host).start()

    lines = str(raised.value).split("\n")
    assert lines[1:] == ["start", "\\x1b[2J\\x1b[31mred", "END\\x00\\u202eevil", "last"]
    assert all(line.isprintable() for line in lines)


async def test_an_emulator_that_does_not_boot_in_time_is_stopped() -> None:
    host = FakeEmulatorHost(Behaviour(boot_after=1000))

    with pytest.raises(DeviceUnavailable, match="did not boot within 30 seconds"):
        await _launcher(host).start()

    assert host.processes[0].poll() is not None
    assert host.emu_kills == ["emulator-5554"]
    assert not host.removed


async def test_a_failure_while_waiting_stops_the_emulator() -> None:
    class Broken(FakeEmulatorAdb):
        def getprop(self, serial: str) -> str:
            raise RuntimeError("unexpected")

    host = FakeEmulatorHost()

    with pytest.raises(RuntimeError):
        await _launcher(host, adb=Broken(host)).start()

    assert host.processes[0].poll() is not None


async def test_a_cancelled_start_stops_the_emulator_and_removes_its_log() -> None:
    host = FakeEmulatorHost(Behaviour(boot_after=1000))

    async def cancel_after_a_while(seconds: float) -> None:
        await host.sleep(seconds)
        if host.now >= 5:
            raise asyncio.CancelledError

    launcher = AndroidEmulatorLauncher(
        FakeEmulatorAdb(host), host, ENVIRON, clock=host.clock, sleep=cancel_after_a_while
    )

    with pytest.raises(asyncio.CancelledError):
        await launcher.start()

    assert host.processes[0].poll() is not None
    assert host.removed == host.directories


async def test_a_launch_that_fails_leaves_no_directory() -> None:
    host = FakeEmulatorHost(launch_failure=PortError("exec format error"))

    with pytest.raises(PortError, match="exec format error"):
        await _launcher(host).start()

    assert host.removed == host.directories


# The binary


@pytest.mark.parametrize(
    ("environ", "executables", "on_path", "expected"),
    [
        ({"ANDROID_HOME": "/a"}, ("/a/emulator/emulator",), None, "/a/emulator/emulator"),
        ({"ANDROID_SDK_ROOT": "/b"}, ("/b/emulator/emulator",), None, "/b/emulator/emulator"),
        (
            {"ANDROID_HOME": "/a", "ANDROID_SDK_ROOT": "/b"},
            ("/a/emulator/emulator", "/b/emulator/emulator"),
            "/usr/bin/emulator",
            "/a/emulator/emulator",
        ),
        (
            {"ANDROID_HOME": "/a", "ANDROID_SDK_ROOT": "/b"},
            ("/b/emulator/emulator",),
            "/usr/bin/emulator",
            "/b/emulator/emulator",
        ),
        ({"ANDROID_HOME": "/a"}, (), "/usr/bin/emulator", "/usr/bin/emulator"),
        ({"ANDROID_HOME": ""}, (), "/usr/bin/emulator", "/usr/bin/emulator"),
    ],
)
async def test_takes_the_first_usable_binary(
    environ: dict[str, str], executables: tuple[str, ...], on_path: str | None, expected: str
) -> None:
    host = FakeEmulatorHost(executables=executables, on_path=on_path)

    await _launcher(host, environ).start()

    assert host.commands[0][0] == expected


@pytest.mark.parametrize("on_path", [None, "/opt/sdk/tools/emulator"])
async def test_a_missing_binary_is_reported(on_path: str | None) -> None:
    host = FakeEmulatorHost(executables=(), on_path=on_path)

    with pytest.raises(PortError, match=r"Android Emulator package.*bombarda doctor"):
        await _launcher(host).start()


# Acceleration and the adb server


async def test_without_kvm_nothing_is_started() -> None:
    host = FakeEmulatorHost(kvm=False)

    with pytest.raises(PortError, match="/dev/kvm is missing"):
        await _launcher(host).start()

    assert not host.processes


async def test_kvm_the_user_cannot_use_is_reported() -> None:
    host = FakeEmulatorHost(kvm_writable=False)

    with pytest.raises(PortError, match="`kvm` group"):
        await _launcher(host).start()

    assert not host.processes


async def test_an_adb_server_on_another_host_is_refused() -> None:
    host = FakeEmulatorHost()
    adb = FakeEmulatorAdb(host, server_host="192.0.2.7")

    with pytest.raises(PortError, match="on this host"):
        await _launcher(host, adb=adb).start()

    assert not host.processes


async def test_starts_the_adb_server_with_the_system_adb_when_none_answers() -> None:
    host = FakeEmulatorHost()
    adb = FakeEmulatorAdb(host, answers=False)

    await _launcher(host, adb=adb).start()

    assert adb.started_with == ["/usr/bin/adb"]


# The AVD


@pytest.mark.parametrize(
    ("avds", "wanted", "expected"),
    [
        ("Pixel\n", "", "Pixel"),
        ("Pixel\nTablet\n", "Tablet", "Tablet"),
        ("Pixel\n", "Pixel", "Pixel"),
    ],
)
async def test_chooses_the_avd(avds: str, wanted: str, expected: str) -> None:
    host = FakeEmulatorHost(avds=avds)

    await _launcher(host, {**ENVIRON, "BOMBARDA_AVD": wanted}).start()

    assert _option(host.commands[0], "-avd") == expected


@pytest.mark.parametrize(
    ("avds", "wanted", "message"),
    [
        ("", "", "there is no AVD: create one"),
        ("", "Pixel", "there is no AVD: create one"),
        (
            "Pixel\nTablet\n",
            "",
            r"set BOMBARDA_AVD or avd in the \[emulator\] table of the configuration file "
            "to one of: Pixel, Tablet$",
        ),
        ("Pixel\nTablet\n", "Watch", "^BOMBARDA_AVD names no AVD: 'Watch'; available: Pixel, "),
    ],
)
async def test_no_avd_can_be_chosen(avds: str, wanted: str, message: str) -> None:
    host = FakeEmulatorHost(avds=avds)

    with pytest.raises(PortError, match=message):
        await _launcher(host, {**ENVIRON, "BOMBARDA_AVD": wanted}).start()

    assert not host.processes


@pytest.mark.parametrize(
    ("variable", "expected"),
    [(None, "Tablet"), ("", "Tablet"), ("Pixel", "Pixel")],
    ids=["unset", "empty", "set"],
)
async def test_the_variable_takes_precedence_over_the_configured_avd(
    variable: str | None, expected: str
) -> None:
    host = FakeEmulatorHost(avds="Pixel\nTablet\n")
    environ = ENVIRON if variable is None else {**ENVIRON, "BOMBARDA_AVD": variable}

    await _launcher(host, environ, configured_avd="Tablet").start()

    assert _option(host.commands[0], "-avd") == expected


async def test_a_configured_avd_that_does_not_exist_names_where_it_comes_from() -> None:
    host = FakeEmulatorHost(avds="Pixel\n")

    with pytest.raises(
        PortError,
        match=r"^avd in the \[emulator\] table of the configuration file names no AVD: 'Watch'",
    ):
        await _launcher(host, configured_avd="Watch").start()

    assert not host.processes


# Ports


async def test_takes_the_lowest_pair_of_free_ports_that_adb_does_not_list() -> None:
    host = FakeEmulatorHost(busy={5556, 5559})
    # `emulator-5554` is known to adb although nothing here listens on its ports.
    adb = FakeEmulatorAdb(host, FakeAdbDevice("emulator-5554", state="offline"))

    emulator = await _launcher(host, adb=adb).start()

    assert emulator.device == DeviceId("emulator-5560")


async def test_fails_when_every_port_is_taken() -> None:
    host = FakeEmulatorHost(busy=set(range(5554, 5684)))

    with pytest.raises(PortError, match="no free emulator port between 5554 and 5682"):
        await _launcher(host).start()

    assert not host.processes


# Whether the emulator whose port was taken stays running or exits.
@pytest.mark.parametrize("exits_after", [None, 0])
async def test_a_port_taken_during_the_launch_moves_to_the_next_one(
    exits_after: float | None,
) -> None:
    host = FakeEmulatorHost(raced={5554}, first_exits_after=exits_after)

    emulator = await _launcher(host).start()

    assert emulator.device == DeviceId("emulator-5556")
    first, second = host.processes
    assert first.poll() is not None
    assert second.poll() is None
    # The console on 5554 is somebody else's: it must never be told to quit.
    assert not host.emu_kills
    assert host.removed == host.directories[:1]


@pytest.mark.parametrize("address", ["127.0.0.2", "0.0.0.0"])
async def test_a_port_taken_on_another_loopback_address_counts_as_taken(address: str) -> None:
    host = FakeEmulatorHost(raced={5554}, busy_address=address)

    emulator = await _launcher(host).start()

    assert emulator.device == DeviceId("emulator-5556")
    assert not host.emu_kills


async def test_gives_up_after_the_ports_of_three_launches_were_taken() -> None:
    host = FakeEmulatorHost(raced={5554, 5556, 5558, 5560})

    with pytest.raises(PortError, match="tried 5554, 5556, 5558"):
        await _launcher(host).start()

    assert len(host.processes) == 3
    assert all(process.poll() is not None for process in host.processes)
    assert not host.emu_kills


# Stopping


async def test_stops_through_the_console_and_removes_the_log() -> None:
    host = FakeEmulatorHost()
    emulator = await _launcher(host).start()

    await emulator.stop()
    await emulator.stop()

    [process] = host.processes
    assert host.emu_kills == ["emulator-5554"]
    assert process.poll() == 0
    assert not process.terminated
    assert not process.killed
    assert set(host.removed) == set(host.directories)


@pytest.mark.parametrize(
    "behaviour", [Behaviour(obeys_emu_kill=False), Behaviour(emu_kill_fails=True)]
)
async def test_terminates_a_process_that_emu_kill_does_not_end(behaviour: Behaviour) -> None:
    host = FakeEmulatorHost(behaviour)
    emulator = await _launcher(host).start()

    await emulator.stop()

    [process] = host.processes
    assert process.terminated
    assert not process.killed


async def test_kills_a_process_that_ignores_everything() -> None:
    host = FakeEmulatorHost(Behaviour(obeys_emu_kill=False, obeys_terminate=False))
    emulator = await _launcher(host).start()

    await emulator.stop()

    assert host.processes[0].killed


async def test_without_adb_the_process_is_terminated() -> None:
    host = FakeEmulatorHost()
    emulator = await _launcher(host, adb=FakeEmulatorAdb(host, adb=None)).start()

    await emulator.stop()

    assert not host.emu_kills
    assert host.processes[0].terminated


async def test_does_not_tell_a_console_it_does_not_own_to_quit() -> None:
    host = FakeEmulatorHost()
    emulator = await _launcher(host).start()
    host.processes[0].listens = False

    await emulator.stop()

    assert not host.emu_kills
    assert host.processes[0].terminated


async def test_stopping_an_emulator_that_already_exited_only_cleans_up() -> None:
    host = FakeEmulatorHost()
    emulator = await _launcher(host).start()
    host.processes[0].code = 0

    await emulator.stop()

    assert not host.emu_kills
    assert not host.processes[0].terminated
    assert host.removed == host.directories


async def test_a_cancelled_stop_still_ends_the_process() -> None:
    class Cancelled(FakeEmulatorAdb):
        def system_adb(self) -> str | None:
            raise asyncio.CancelledError

    host = FakeEmulatorHost()
    emulator = await _launcher(host, adb=Cancelled(host)).start()

    with pytest.raises(asyncio.CancelledError):
        await emulator.stop()

    assert host.processes[0].killed
    assert host.removed == host.directories


# The contract of the port


class FakeHostHarness(EmulatorLauncherHarness):
    def __init__(self) -> None:
        host = FakeEmulatorHost()
        adb = FakeEmulatorAdb(host)
        self.launcher = _launcher(host, adb=adb)
        self.driver = AndroidDriver(adb)


class TestAndroidEmulatorLauncher(EmulatorLauncherContract):
    @pytest.fixture
    def harness(self) -> EmulatorLauncherHarness:
        return FakeHostHarness()
