# SPDX-License-Identifier: Apache-2.0
"""to_record and from_record."""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar, cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain import commands
from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.command_record import (
    ENTRY_VERSION,
    SCHEMA_VERSION,
    executed_from_record,
    executed_to_record,
    from_record,
    to_record,
)
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import (
    ActionCommand,
    BackCommand,
    InputTextCommand,
    LongPressCommand,
    Orientation,
    RotateCommand,
    SendIntentCommand,
    TapBurstCommand,
    TapCommand,
)
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.geometry import Coordinates
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import (
    ComponentKind,
    ComponentName,
    ExtraType,
    IntentExtra,
    IntentSpec,
)
from bombarda.domain.secret import Placeholder, TextTemplate
from bombarda.domain.ui_tree import NodeSelector
from tests.domain.command_strategies import ANY_COMMAND, COMMANDS


def is_primitive(value: object) -> bool:
    if value is None or type(value) in (str, int, float, bool):
        return True
    if type(value) is list:
        return all(is_primitive(item) for item in cast("list[object]", value))
    if type(value) is dict:
        mapping = cast("dict[object, object]", value)
        return all(type(key) is str and is_primitive(item) for key, item in mapping.items())
    return False


def test_every_command_has_a_generator() -> None:
    declared = {
        subclass
        for subclass in ActionCommand.__subclasses__()
        if subclass.__module__ == commands.__name__
    }

    assert set(COMMANDS) == declared


@pytest.mark.parametrize("subclass", COMMANDS, ids=lambda subclass: subclass.__name__)
@given(data=st.data())
def test_a_command_survives_its_record(subclass: type[ActionCommand], data: st.DataObject) -> None:
    command = data.draw(COMMANDS[subclass])

    record = to_record(command)

    assert record["kind"] == subclass.kind
    assert record["schema_version"] == SCHEMA_VERSION
    assert is_primitive(record)
    assert from_record(record) == command
    assert from_record(json.loads(json.dumps(record))) == command


def test_the_format_of_a_record() -> None:
    command = TapBurstCommand(
        Coordinates(1, 2), 3, timedelta(milliseconds=5), NodeSelector(resource_id="ok")
    )

    assert to_record(command) == {
        "kind": "tap_burst",
        "schema_version": 1,
        "point": {"x": 1, "y": 2},
        "count": 3,
        "interval_us": 5000,
        "target": {"resource_id": "ok", "description": None, "text": None, "index": 0},
    }


def test_placeholders_are_written_by_name_and_literal_text_stays_literal() -> None:
    template = TextTemplate(("{{password}}", Placeholder.PASSWORD))

    record = to_record(InputTextCommand(template))

    assert record["text"] == [{"literal": "{{password}}"}, {"placeholder": "PASSWORD"}]


def test_a_nan_extra_stays_nan() -> None:
    intent = IntentSpec(action="a", extras=(IntentExtra("k", ExtraType.FLOAT, math.nan),))

    decoded = from_record(json.loads(json.dumps(to_record(SendIntentCommand(intent)))))

    assert isinstance(decoded, SendIntentCommand)
    value = decoded.intent.extras[0].value
    assert isinstance(value, float)
    assert math.isnan(value)


def record_of(command: ActionCommand) -> dict[str, Any]:
    """The record as it is read back from a file, free to be altered."""
    decoded: dict[str, Any] = json.loads(json.dumps(to_record(command)))
    return decoded


TAP = TapCommand(Coordinates(1, 2), NodeSelector(text="ok"))
INPUT = InputTextCommand(TextTemplate(("a", Placeholder.USERNAME)))
INTENT = SendIntentCommand(
    IntentSpec(
        component=ComponentName(PackageName("a.b"), "a.b.C", ComponentKind.ACTIVITY),
        extras=(IntentExtra("k", ExtraType.INT_LIST, (1,)),),
        categories=("c",),
    )
)

Corruption = Callable[[dict[str, Any]], object]

CORRUPTIONS: dict[str, tuple[ActionCommand, Corruption]] = {
    "no kind": (TAP, lambda r: r.pop("kind")),
    "unknown kind": (TAP, lambda r: r.update(kind="fly")),
    "kind is not a string": (TAP, lambda r: r.update(kind=1)),
    "no version": (TAP, lambda r: r.pop("schema_version")),
    "older version": (TAP, lambda r: r.update(schema_version=0)),
    "newer version": (TAP, lambda r: r.update(schema_version=2)),
    "version is a boolean": (TAP, lambda r: r.update(schema_version=True)),
    "missing argument": (TAP, lambda r: r.pop("target")),
    "unexpected argument": (TAP, lambda r: r.update(extra=1)),
    "unexpected argument without arguments": (BackCommand(), lambda r: r.update(extra=1)),
    "point is not a mapping": (TAP, lambda r: r.update(point=[1, 2])),
    "coordinate is a string": (TAP, lambda r: r["point"].update(x="1")),
    "coordinate is a boolean": (TAP, lambda r: r["point"].update(x=True)),
    "negative coordinate": (TAP, lambda r: r["point"].update(x=-1)),
    "selector without a field": (TAP, lambda r: r["target"].update(text=None)),
    "selector text is a number": (TAP, lambda r: r["target"].update(text=1)),
    "duration out of range": (
        LongPressCommand(Coordinates(1, 2), timedelta(seconds=1)),
        lambda r: r.update(duration_us=10**30),
    ),
    "broken invariant": (
        TapBurstCommand(Coordinates(1, 2), 2, timedelta()),
        lambda r: r.update(count=1),
    ),
    "unknown orientation": (
        RotateCommand(Orientation.PORTRAIT),
        lambda r: r.update(orientation="diagonal"),
    ),
    "text is not a list": (INPUT, lambda r: r.update(text="a")),
    "text part is not a mapping": (INPUT, lambda r: r.update(text=["a"])),
    "unknown placeholder": (INPUT, lambda r: r["text"][1].update(placeholder="TOKEN")),
    "literal and placeholder": (INPUT, lambda r: r["text"][1].update(literal="a")),
    "component of an invalid package": (
        INTENT,
        lambda r: r["intent"]["component"].update(package="a"),
    ),
    "extra of the wrong type": (INTENT, lambda r: r["intent"]["extras"][0].update(value=["1"])),
    "category is not a string": (INTENT, lambda r: r["intent"].update(categories=[1])),
}


@pytest.mark.parametrize(("command", "corrupt"), CORRUPTIONS.values(), ids=CORRUPTIONS)
def test_a_malformed_record_is_rejected(command: ActionCommand, corrupt: Corruption) -> None:
    record = record_of(command)
    assert from_record(record) == command
    corrupt(record)

    with pytest.raises(InvariantViolation):
        from_record(record)


def test_a_command_without_a_record_format_is_rejected() -> None:
    @dataclass(frozen=True)
    class UnknownCommand(ActionCommand):
        kind: ClassVar[str] = "unknown"

    with pytest.raises(InvariantViolation):
        to_record(UnknownCommand())


# --- executed commands

NOW = datetime(2026, 12, 19, 10, tzinfo=UTC)
INSTANTS = st.datetimes(
    min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1), timezones=st.just(UTC)
)


def executed(
    sequence: int,
    command: ActionCommand,
    started_at: datetime,
    duration: timedelta,
    result: CommandResult,
) -> ExecutedCommand:
    return ExecutedCommand(sequence, command, started_at, started_at + duration, result)


EXECUTED = st.builds(
    executed,
    st.integers(min_value=0),
    ANY_COMMAND,
    INSTANTS,
    st.timedeltas(timedelta(), timedelta(minutes=5)),
    st.builds(CommandResult, st.sampled_from(CommandStatus), st.none() | st.text()),
)


@given(entry=EXECUTED)
def test_an_executed_command_survives_its_record(entry: ExecutedCommand) -> None:
    record = executed_to_record(entry)

    assert is_primitive(record)
    assert executed_from_record(record) == entry
    assert executed_from_record(json.loads(json.dumps(record))) == entry


def test_the_format_of_an_executed_command_record() -> None:
    entry = ExecutedCommand(
        7,
        BackCommand(),
        NOW,
        NOW + timedelta(milliseconds=250),
        CommandResult(CommandStatus.FAILED, "no window"),
    )

    assert executed_to_record(entry) == {
        "entry_version": 1,
        "sequence": 7,
        "command": {"kind": "back", "schema_version": 1},
        "started_at": "2026-12-19T10:00:00.000000+00:00",
        "finished_at": "2026-12-19T10:00:00.250000+00:00",
        "status": "failed",
        "detail": "no window",
    }
    assert ENTRY_VERSION == SCHEMA_VERSION == 1  # they move independently from here


ENTRY = ExecutedCommand(3, TAP, NOW, NOW + timedelta(seconds=1), CommandResult(CommandStatus.DONE))


def entry_record() -> dict[str, Any]:
    decoded: dict[str, Any] = json.loads(json.dumps(executed_to_record(ENTRY)))
    return decoded


ENTRY_CORRUPTIONS: dict[str, Corruption] = {
    "no version": lambda r: r.pop("entry_version"),
    "older version": lambda r: r.update(entry_version=0),
    "newer version": lambda r: r.update(entry_version=2),
    "version is a boolean": lambda r: r.update(entry_version=True),
    "command version as entry version": lambda r: r.update(schema_version=r.pop("entry_version")),
    "missing field": lambda r: r.pop("detail"),
    "unexpected field": lambda r: r.update(extra=1),
    "sequence is a string": lambda r: r.update(sequence="3"),
    "negative sequence": lambda r: r.update(sequence=-1),
    "command is not a mapping": lambda r: r.update(command=["tap"]),
    "malformed command": lambda r: r["command"].pop("target"),
    "unknown command version": lambda r: r["command"].update(schema_version=2),
    "time is a number": lambda r: r.update(started_at=0),
    "naive time": lambda r: r.update(started_at="2026-12-19T10:00:00.000000"),
    "time without microseconds": lambda r: r.update(started_at="2026-12-19T10:00:00+00:00"),
    "time in Z form": lambda r: r.update(started_at="2026-12-19T10:00:00.000000Z"),
    "time not in UTC": lambda r: r.update(started_at="2026-12-19T11:00:00.000000+01:00"),
    "time with a space": lambda r: r.update(started_at="2026-12-19 10:00:00.000000+00:00"),
    "impossible date": lambda r: r.update(started_at="2026-13-19T10:00:00.000000+00:00"),
    "finished before it started": lambda r: r.update(
        finished_at="2026-12-19T09:59:59.999999+00:00"
    ),
    "unknown status": lambda r: r.update(status="skipped"),
    "detail is a number": lambda r: r.update(detail=1),
}


@pytest.mark.parametrize("corrupt", ENTRY_CORRUPTIONS.values(), ids=ENTRY_CORRUPTIONS)
def test_a_malformed_executed_command_record_is_rejected(corrupt: Corruption) -> None:
    record = entry_record()
    assert executed_from_record(record) == ENTRY
    corrupt(record)

    with pytest.raises(InvariantViolation):
        executed_from_record(record)
