# SPDX-License-Identifier: Apache-2.0
"""Launching, stopping and watching an app over a fake transport."""

from datetime import UTC, datetime

import pytest

from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import LaunchAppCommand, StopAppCommand
from bombarda.domain.errors import CommandFailed, DeviceUnavailable
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.secret import Placeholder, Secret
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport

pytestmark = pytest.mark.asyncio

APP = PackageName("com.example.app")
SERIAL = DeviceId("SERIAL1")
MAIN = "com.example.app/.MainActivity"


async def test_launches_the_launcher_activity() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", resolved=f"priority=0\n{MAIN}\n"))

    result = await AndroidDriver(transport).execute(SERIAL, APP, LaunchAppCommand(), {})

    assert result == CommandResult(CommandStatus.DONE)
    assert transport.acted == [f"start {MAIN}"]


async def test_picks_an_activity_when_the_system_would_show_its_chooser() -> None:
    device = FakeAdbDevice(
        "SERIAL1",
        resolved="android/com.android.internal.app.ResolverActivity\n",
        activities=f"2 activities found:\n{MAIN}\ncom.example.app/.Other\n",
    )
    transport = FakeAdbTransport(device)

    await AndroidDriver(transport).execute(SERIAL, APP, LaunchAppCommand(), {})

    assert transport.acted == [f"start {MAIN}"]


async def test_cannot_launch_an_app_without_a_launcher_activity() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1"))

    with pytest.raises(CommandFailed, match="no launcher activity"):
        await AndroidDriver(transport).execute(SERIAL, APP, LaunchAppCommand(), {})

    assert transport.acted == []


async def test_a_start_the_system_refuses_is_a_failed_command_without_secrets() -> None:
    refused = "Error: Permission Denial for alice-4821\n"
    device = FakeAdbDevice("SERIAL1", resolved=MAIN, started=refused)

    result = await AndroidDriver(FakeAdbTransport(device)).execute(
        SERIAL, APP, LaunchAppCommand(), {Placeholder.USERNAME: Secret("alice-4821")}
    )

    assert result.status is CommandStatus.FAILED
    assert result.detail == "Error: Permission Denial for {{username}}"


async def test_a_start_with_no_answer_launched_the_app(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # An activity that crashes while it starts leaves Android 10 without an answer.
    device = FakeAdbDevice("SERIAL1", resolved=MAIN, started=None)

    result = await AndroidDriver(FakeAdbTransport(device)).execute(
        SERIAL, APP, LaunchAppCommand(), {}
    )

    assert result == CommandResult(CommandStatus.DONE)
    assert "did not draw in time" in caplog.text


async def test_no_answer_from_a_lost_device_is_not_a_launch() -> None:
    device = FakeAdbDevice("SERIAL1", resolved=MAIN, started=None, lost_in_start=True)

    with pytest.raises(DeviceUnavailable):
        await AndroidDriver(FakeAdbTransport(device)).execute(SERIAL, APP, LaunchAppCommand(), {})


async def test_stops_the_app() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1"))

    result = await AndroidDriver(transport).execute(SERIAL, APP, StopAppCommand(), {})

    assert result == CommandResult(CommandStatus.DONE)
    assert transport.acted == ["stop com.example.app"]


async def test_a_stop_that_prints_an_error_failed() -> None:
    device = FakeAdbDevice("SERIAL1", stopped="Error: no permission\n")

    result = await AndroidDriver(FakeAdbTransport(device)).execute(
        SERIAL, APP, StopAppCommand(), {}
    )

    assert result == CommandResult(CommandStatus.FAILED, "Error: no permission")


@pytest.mark.parametrize(("pids", "running"), [("", False), ("4321\n", True)])
async def test_tells_whether_the_app_has_a_process(pids: str, running: bool) -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", pids=pids))

    assert await AndroidDriver(transport).is_running(SERIAL, APP) is running


@pytest.mark.parametrize("command", [LaunchAppCommand(), StopAppCommand()])
async def test_needs_a_reachable_device(command: LaunchAppCommand | StopAppCommand) -> None:
    driver = AndroidDriver(FakeAdbTransport())

    with pytest.raises(DeviceUnavailable):
        await driver.execute(SERIAL, APP, command, {})
    with pytest.raises(DeviceUnavailable):
        await driver.is_running(SERIAL, APP)


async def test_reads_the_clock_of_the_device() -> None:
    transport = FakeAdbTransport(FakeAdbDevice("SERIAL1", clock="1797704330.25\n"))

    assert await AndroidDriver(transport).device_time(SERIAL) == datetime(
        2026, 12, 19, 18, 18, 50, 250000, tzinfo=UTC
    )


async def test_the_clock_of_an_unreachable_device_is_unavailable() -> None:
    with pytest.raises(DeviceUnavailable):
        await AndroidDriver(FakeAdbTransport()).device_time(SERIAL)
