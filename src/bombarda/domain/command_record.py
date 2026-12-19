# SPDX-License-Identifier: Apache-2.0
"""Commands as records of primitive values, for replay and reports (ADR-0011).

A record holds strings, numbers, booleans, `None`, lists and dictionaries, plus the `kind` tag
of the command and the version of the format. Encoding it and writing files belong to the
reporting adapter.

A secret never reaches a record: a `TextTemplate` holds placeholders, written by name.

An executed command has a record of its own, the step of a replay (ADR-0049): the record of its
command, its sequence, its times and its result. Its `entry_version` and the `schema_version` of
the command it holds move independently.

Reading is strict: a missing, unexpected or mistyped field raises `InvariantViolation`, so a
record is never replayed as something other than what it says.
"""

import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import TypeVar, cast

from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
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

SCHEMA_VERSION = 1
ENTRY_VERSION = 1

# The one form of a time in a record: microseconds and the UTC offset, so the round trip is exact.
_INSTANT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{6}\+00:00")

_MICROSECOND = timedelta(microseconds=1)

_WITHOUT_ARGUMENTS: dict[str, type[ActionCommand]] = {
    command.kind: command
    for command in (
        BackCommand,
        LaunchAppCommand,
        StopAppCommand,
        BackgroundAppCommand,
        ForegroundAppCommand,
        KillProcessCommand,
        ClearAppDataCommand,
    )
}

_Member = TypeVar("_Member", bound=Enum)


def to_record(command: ActionCommand) -> Mapping[str, object]:
    """Return the record of a command. `from_record` gives back an equal command."""
    return {"kind": command.kind, "schema_version": SCHEMA_VERSION, **_arguments(command)}


def from_record(record: Mapping[str, object]) -> ActionCommand:
    """Return the command of a record.

    Raise InvariantViolation if the kind or the version is unknown, or the record is malformed.
    """
    kind = _string(record.get("kind"))
    version = _integer(record.get("schema_version"))
    if version != SCHEMA_VERSION:
        raise InvariantViolation(f"unknown schema version: {version}")
    if kind in _WITHOUT_ARGUMENTS:
        _read(record)
        return _WITHOUT_ARGUMENTS[kind]()
    match kind:
        case TapCommand.kind:
            point, target = _read(record, "point", "target")
            return TapCommand(_point(point), _selector(target))
        case TapBurstCommand.kind:
            point, count, interval, target = _read(
                record, "point", "count", "interval_us", "target"
            )
            return TapBurstCommand(
                _point(point), _integer(count), _duration(interval), _selector(target)
            )
        case LongPressCommand.kind:
            point, duration = _read(record, "point", "duration_us")
            return LongPressCommand(_point(point), _duration(duration))
        case SwipeCommand.kind:
            start, end, duration = _read(record, "start", "end", "duration_us")
            return SwipeCommand(_point(start), _point(end), _duration(duration))
        case InputTextCommand.kind:
            text, target = _read(record, "text", "target")
            return InputTextCommand(_template(text), _selector(target))
        case SendIntentCommand.kind:
            (intent,) = _read(record, "intent")
            return SendIntentCommand(_intent(intent))
        case RotateCommand.kind:
            (orientation,) = _read(record, "orientation")
            return RotateCommand(_member(Orientation, orientation))
        case SetNetworkCommand.kind:
            (state,) = _read(record, "state")
            return SetNetworkCommand(_member(NetworkState, state))
        case RevokePermissionCommand.kind:
            (permission,) = _read(record, "permission")
            return RevokePermissionCommand(_string(permission))
        case GrantPermissionCommand.kind:
            (permission,) = _read(record, "permission")
            return GrantPermissionCommand(_string(permission))
        case _:
            raise InvariantViolation(f"unknown command kind: {kind!r}")


def executed_to_record(entry: ExecutedCommand) -> Mapping[str, object]:
    """Return the record of an executed command. `executed_from_record` gives back an equal one."""
    return {
        "entry_version": ENTRY_VERSION,
        "sequence": entry.sequence,
        "command": dict(to_record(entry.command)),
        "started_at": _instant_record(entry.started_at),
        "finished_at": _instant_record(entry.finished_at),
        "status": entry.result.status.value,
        "detail": entry.result.detail,
    }


def executed_from_record(record: Mapping[str, object]) -> ExecutedCommand:
    """Return the executed command of a record.

    Raise InvariantViolation if the version is unknown or the record is malformed.
    """
    version = _integer(record.get("entry_version"))
    if version != ENTRY_VERSION:
        raise InvariantViolation(f"unknown entry version: {version}")
    sequence, command, started_at, finished_at, status, detail = _fields(
        record,
        "entry_version",
        "sequence",
        "command",
        "started_at",
        "finished_at",
        "status",
        "detail",
    )[1:]
    return ExecutedCommand(
        _integer(sequence),
        from_record(_mapping(command)),
        _instant(started_at),
        _instant(finished_at),
        CommandResult(_member(CommandStatus, status), _optional_string(detail)),
    )


# --- writing


def _instant_record(instant: datetime) -> str:
    return instant.astimezone(UTC).isoformat(timespec="microseconds")


def _arguments(command: ActionCommand) -> dict[str, object]:
    match command:
        case TapCommand():
            return {
                "point": _point_record(command.point),
                "target": _selector_record(command.target),
            }
        case TapBurstCommand():
            return {
                "point": _point_record(command.point),
                "count": command.count,
                "interval_us": command.interval // _MICROSECOND,
                "target": _selector_record(command.target),
            }
        case LongPressCommand():
            return {
                "point": _point_record(command.point),
                "duration_us": command.duration // _MICROSECOND,
            }
        case SwipeCommand():
            return {
                "start": _point_record(command.start),
                "end": _point_record(command.end),
                "duration_us": command.duration // _MICROSECOND,
            }
        case InputTextCommand():
            return {
                "text": [_part_record(part) for part in command.text.parts],
                "target": _selector_record(command.target),
            }
        case SendIntentCommand():
            return {"intent": _intent_record(command.intent)}
        case RotateCommand():
            return {"orientation": command.orientation.value}
        case SetNetworkCommand():
            return {"state": command.state.value}
        case RevokePermissionCommand() | GrantPermissionCommand():
            return {"permission": command.permission}
        case _ if command.kind in _WITHOUT_ARGUMENTS:
            return {}
        case _:
            raise InvariantViolation(f"no record format for {type(command).__name__}")


def _point_record(point: Coordinates) -> dict[str, object]:
    return {"x": point.x, "y": point.y}


def _selector_record(selector: NodeSelector | None) -> dict[str, object] | None:
    if selector is None:
        return None
    return {
        "resource_id": selector.resource_id,
        "description": selector.description,
        "text": selector.text,
        "index": selector.index,
    }


def _part_record(part: str | Placeholder) -> dict[str, object]:
    if isinstance(part, Placeholder):
        return {"placeholder": part.name}
    return {"literal": part}


def _intent_record(intent: IntentSpec) -> dict[str, object]:
    component = intent.component
    return {
        "action": intent.action,
        "component": None
        if component is None
        else {
            "package": component.package.value,
            "class_name": component.class_name,
            "kind": component.kind.value,
        },
        "data_uri": intent.data_uri,
        "extras": [_extra_record(extra) for extra in intent.extras],
        "categories": list(intent.categories),
        "flags": intent.flags,
    }


def _extra_record(extra: IntentExtra) -> dict[str, object]:
    value = list(extra.value) if isinstance(extra.value, tuple) else extra.value
    return {"key": extra.key, "type": extra.type.value, "value": value}


# --- reading


def _fields(value: object, *names: str) -> list[object]:
    """Return the values of a mapping that has exactly these fields, in the order given."""
    if not isinstance(value, Mapping):
        raise InvariantViolation(f"expected a mapping, got a {type(value).__name__}")
    mapping = cast("Mapping[object, object]", value)
    if set(mapping) != set(names):
        found = sorted(str(name) for name in mapping)
        raise InvariantViolation(f"expected the fields {sorted(names)}, got {found}")
    return [mapping[name] for name in names]


def _mapping(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise InvariantViolation(f"expected a mapping, got a {type(value).__name__}")
    return cast("Mapping[str, object]", value)


def _read(record: Mapping[str, object], *arguments: str) -> list[object]:
    """Return the arguments of a command record, which holds nothing else."""
    return _fields(record, "kind", "schema_version", *arguments)[2:]


def _items(value: object) -> list[object]:
    if not isinstance(value, list):
        raise InvariantViolation(f"expected a list, got a {type(value).__name__}")
    return cast("list[object]", value)


def _string(value: object) -> str:
    if not isinstance(value, str):
        raise InvariantViolation(f"expected a string, got a {type(value).__name__}")
    return value


def _optional_string(value: object) -> str | None:
    return None if value is None else _string(value)


def _integer(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):  # bool is a subclass of int
        raise InvariantViolation(f"expected an integer, got a {type(value).__name__}")
    return value


def _instant(value: object) -> datetime:
    text = _string(value)
    if not _INSTANT.fullmatch(text):
        raise InvariantViolation(f"expected a UTC time with microseconds, got {text!r}")
    try:
        return datetime.fromisoformat(text)
    except ValueError as error:
        raise InvariantViolation(f"not a valid time: {text!r}") from error


def _member(enum: type[_Member], value: object) -> _Member:
    for member in enum:
        if member.value == value:
            return member
    raise InvariantViolation(f"unknown {enum.__name__}: {value!r}")


def _duration(value: object) -> timedelta:
    microseconds = _integer(value)
    try:
        return timedelta(microseconds=microseconds)
    except OverflowError as error:
        raise InvariantViolation(f"duration out of range: {microseconds} us") from error


def _point(value: object) -> Coordinates:
    x, y = _fields(value, "x", "y")
    return Coordinates(_integer(x), _integer(y))


def _selector(value: object) -> NodeSelector | None:
    if value is None:
        return None
    resource_id, description, text, index = _fields(
        value, "resource_id", "description", "text", "index"
    )
    return NodeSelector(
        _optional_string(resource_id),
        _optional_string(description),
        _optional_string(text),
        _integer(index),
    )


def _template(value: object) -> TextTemplate:
    return TextTemplate(tuple(_part(item) for item in _items(value)))


def _part(value: object) -> str | Placeholder:
    if isinstance(value, Mapping) and "placeholder" in value:
        (name,) = _fields(cast("object", value), "placeholder")
        placeholder = Placeholder.__members__.get(_string(name))
        if placeholder is None:
            raise InvariantViolation(f"unknown placeholder: {name!r}")
        return placeholder
    (literal,) = _fields(cast("object", value), "literal")
    return _string(literal)


def _intent(value: object) -> IntentSpec:
    action, component, data_uri, extras, categories, flags = _fields(
        value, "action", "component", "data_uri", "extras", "categories", "flags"
    )
    return IntentSpec(
        action=_optional_string(action),
        component=_component(component),
        data_uri=_optional_string(data_uri),
        extras=tuple(_extra(item) for item in _items(extras)),
        categories=tuple(_string(item) for item in _items(categories)),
        flags=_integer(flags),
    )


def _component(value: object) -> ComponentName | None:
    if value is None:
        return None
    package, class_name, kind = _fields(value, "package", "class_name", "kind")
    return ComponentName(
        PackageName(_string(package)), _string(class_name), _member(ComponentKind, kind)
    )


def _extra(value: object) -> IntentExtra:
    key, declared, raw = _fields(value, "key", "type", "value")
    held = tuple(cast("list[object]", raw)) if isinstance(raw, list) else raw
    # IntentExtra checks that the value matches the declared type.
    return IntentExtra(_string(key), _member(ExtraType, declared), cast("ExtraValue", held))
