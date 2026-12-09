# SPDX-License-Identifier: Apache-2.0
"""The ActionCommand hierarchy."""

from datetime import timedelta

import pytest

from bombarda.domain import commands
from bombarda.domain.commands import (
    ActionCommand,
    BackCommand,
    BackgroundAppCommand,
    ClearAppDataCommand,
    ForegroundAppCommand,
    GrantPermissionCommand,
    InputTextCommand,
    KillProcessCommand,
    LaunchAppCommand,
    LongPressCommand,
    RevokePermissionCommand,
    RotateCommand,
    SendIntentCommand,
    SetNetworkCommand,
    StopAppCommand,
    SwipeCommand,
    TapBurstCommand,
    TapCommand,
)
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.geometry import Coordinates

POINT = Coordinates(1, 2)
MOMENT = timedelta(microseconds=1)

# The tags are written in reports: changing one breaks the replay of the reports that hold it.
KINDS: dict[type[ActionCommand], str] = {
    TapCommand: "tap",
    TapBurstCommand: "tap_burst",
    LongPressCommand: "long_press",
    SwipeCommand: "swipe",
    InputTextCommand: "input_text",
    BackCommand: "back",
    SendIntentCommand: "send_intent",
    RotateCommand: "rotate",
    SetNetworkCommand: "set_network",
    RevokePermissionCommand: "revoke_permission",
    GrantPermissionCommand: "grant_permission",
    LaunchAppCommand: "launch_app",
    StopAppCommand: "stop_app",
    BackgroundAppCommand: "background_app",
    ForegroundAppCommand: "foreground_app",
    KillProcessCommand: "kill_process",
    ClearAppDataCommand: "clear_app_data",
}


def test_every_command_has_its_own_stable_tag() -> None:
    declared = {
        subclass
        for subclass in ActionCommand.__subclasses__()
        if subclass.__module__ == commands.__name__
    }

    assert declared == set(KINDS)
    assert {subclass: subclass.kind for subclass in declared} == KINDS
    assert len(set(KINDS.values())) == len(KINDS)


def test_the_base_command_cannot_be_created() -> None:
    with pytest.raises(TypeError, match="abstract"):
        ActionCommand()


def test_commands_without_arguments_differ_by_their_class() -> None:
    assert BackCommand() == BackCommand()
    assert LaunchAppCommand() != StopAppCommand()


def test_a_burst_has_at_least_two_taps() -> None:
    assert TapBurstCommand(POINT, count=2, interval=MOMENT).count == 2
    with pytest.raises(InvariantViolation):
        TapBurstCommand(POINT, count=1, interval=MOMENT)


def test_the_interval_of_a_burst_is_not_negative() -> None:
    assert TapBurstCommand(POINT, count=2, interval=timedelta()).interval == timedelta()
    with pytest.raises(InvariantViolation):
        TapBurstCommand(POINT, count=2, interval=-MOMENT)


def test_a_long_press_lasts() -> None:
    assert LongPressCommand(POINT, MOMENT).duration == MOMENT
    with pytest.raises(InvariantViolation):
        LongPressCommand(POINT, timedelta())


def test_a_swipe_lasts() -> None:
    end = Coordinates(1, 3)

    assert SwipeCommand(POINT, end, MOMENT).duration == MOMENT
    with pytest.raises(InvariantViolation):
        SwipeCommand(POINT, end, timedelta())


def test_a_swipe_moves() -> None:
    with pytest.raises(InvariantViolation):
        SwipeCommand(POINT, Coordinates(1, 2), MOMENT)


@pytest.mark.parametrize("command", [RevokePermissionCommand, GrantPermissionCommand])
def test_a_permission_has_a_name(
    command: type[RevokePermissionCommand] | type[GrantPermissionCommand],
) -> None:
    assert command("p").permission == "p"
    with pytest.raises(InvariantViolation):
        command("")
