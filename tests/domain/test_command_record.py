# SPDX-License-Identifier: Apache-2.0
"""to_record and from_record."""

import json
import math
from collections.abc import Callable
from dataclasses import dataclass
from datetime import timedelta
from typing import Any, ClassVar, cast

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain import commands
from bombarda.domain.command_record import SCHEMA_VERSION, from_record, to_record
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
    NetworkState,
    Orientation,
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
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import (
    ComponentKind,
    ComponentName,
    ExtraType,
    ExtraValue,
    IntentExtra,
    IntentSpec,
)
from bombarda.domain.secret import Placeholder, TextTemplate
from bombarda.domain.ui_tree import NodeSelector

OPTIONAL_TEXT = st.none() | st.text()
POINTS = st.builds(Coordinates, st.integers(0, 10_000), st.integers(0, 10_000))
SELECTORS = st.none() | st.tuples(
    OPTIONAL_TEXT, OPTIONAL_TEXT, OPTIONAL_TEXT, st.integers(min_value=0)
).filter(lambda fields: any(fields[:3])).map(lambda fields: NodeSelector(*fields))
DURATIONS = st.timedeltas(min_value=timedelta(microseconds=1))
PERMISSIONS = st.text(min_size=1)
TEMPLATES = st.lists(st.text() | st.sampled_from(Placeholder)).map(
    lambda parts: TextTemplate(tuple(parts))
)

# NaN is covered on its own: it is not equal to itself once decoded.
VALUES: dict[ExtraType, st.SearchStrategy[ExtraValue]] = {
    ExtraType.STRING: st.text(),
    ExtraType.BOOLEAN: st.booleans(),
    ExtraType.INT: st.integers(),
    ExtraType.LONG: st.integers(),
    ExtraType.FLOAT: st.floats(allow_nan=False),
    ExtraType.URI: st.text(),
    ExtraType.COMPONENT: st.text(),
    ExtraType.INT_LIST: st.lists(st.integers()).map(tuple),
    ExtraType.STRING_LIST: st.lists(st.text()).map(tuple),
    ExtraType.NULL: st.none(),
}
EXTRAS = st.one_of(
    *(
        st.builds(IntentExtra, st.text(min_size=1), st.just(declared), values)
        for declared, values in VALUES.items()
    )
)
CLASS_NAMES = st.lists(st.text(alphabet="aZ0_$", min_size=1), min_size=2, max_size=4).map(".".join)
COMPONENTS = st.builds(
    ComponentName,
    st.from_regex(r"[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*", fullmatch=True).map(PackageName),
    CLASS_NAMES,
    st.sampled_from(ComponentKind),
)
INTENTS = st.tuples(
    OPTIONAL_TEXT,
    st.none() | COMPONENTS,
    OPTIONAL_TEXT,
    st.lists(EXTRAS, max_size=4, unique_by=lambda extra: extra.key).map(tuple),
    st.lists(st.text(), max_size=3).map(tuple),
    st.integers(min_value=0),
).filter(lambda fields: any(field is not None for field in fields[:3]))

COMMANDS: dict[type[ActionCommand], st.SearchStrategy[ActionCommand]] = {
    TapCommand: st.builds(TapCommand, POINTS, SELECTORS),
    TapBurstCommand: st.builds(
        TapBurstCommand,
        POINTS,
        st.integers(min_value=2),
        st.timedeltas(min_value=timedelta()),
        SELECTORS,
    ),
    LongPressCommand: st.builds(LongPressCommand, POINTS, DURATIONS),
    SwipeCommand: st.tuples(POINTS, POINTS, DURATIONS)
    .filter(lambda fields: fields[0] != fields[1])
    .map(lambda fields: SwipeCommand(*fields)),
    InputTextCommand: st.builds(InputTextCommand, TEMPLATES, SELECTORS),
    BackCommand: st.just(BackCommand()),
    SendIntentCommand: INTENTS.map(lambda fields: SendIntentCommand(IntentSpec(*fields))),
    RotateCommand: st.builds(RotateCommand, st.sampled_from(Orientation)),
    SetNetworkCommand: st.builds(SetNetworkCommand, st.sampled_from(NetworkState)),
    RevokePermissionCommand: st.builds(RevokePermissionCommand, PERMISSIONS),
    GrantPermissionCommand: st.builds(GrantPermissionCommand, PERMISSIONS),
    LaunchAppCommand: st.just(LaunchAppCommand()),
    StopAppCommand: st.just(StopAppCommand()),
    BackgroundAppCommand: st.just(BackgroundAppCommand()),
    ForegroundAppCommand: st.just(ForegroundAppCommand()),
    KillProcessCommand: st.just(KillProcessCommand()),
    ClearAppDataCommand: st.just(ClearAppDataCommand()),
}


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
