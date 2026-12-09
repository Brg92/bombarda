# SPDX-License-Identifier: Apache-2.0
"""Intents and deep links, described with primitive data.

Payloads are deliberately hostile: quoting and escaping them for a device shell is the job of
the adapter that sends them.
"""

from dataclasses import dataclass
from enum import Enum

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName

ExtraValue = str | bool | int | float | tuple[int, ...] | tuple[str, ...] | None


class ComponentKind(Enum):
    ACTIVITY = "activity"
    SERVICE = "service"
    RECEIVER = "receiver"
    PROVIDER = "provider"


@dataclass(frozen=True)
class ComponentName:
    """A component of an application. `class_name` is fully qualified."""

    package: PackageName
    class_name: str
    kind: ComponentKind

    def __post_init__(self) -> None:
        segments = self.class_name.split(".")
        if len(segments) < 2 or not all(segments):
            raise InvariantViolation(f"not a fully qualified class name: {self.class_name!r}")


class ExtraType(Enum):
    STRING = "string"
    BOOLEAN = "boolean"
    INT = "int"
    LONG = "long"
    FLOAT = "float"
    URI = "uri"
    COMPONENT = "component"
    INT_LIST = "int_list"
    STRING_LIST = "string_list"
    NULL = "null"


@dataclass(frozen=True)
class IntentExtra:
    """One extra of an intent.

    The type is declared, so fuzzing with a "wrong type" means choosing a type the target does
    not expect, not building an inconsistent object.
    """

    key: str
    type: ExtraType
    value: ExtraValue

    def __post_init__(self) -> None:
        if not self.key:
            raise InvariantViolation("the key of an extra cannot be empty")
        if not _matches(self.type, self.value):
            # The value itself stays out of the message.
            raise InvariantViolation(
                f"extra {self.key!r} is declared as {self.type.value} "
                f"but holds a {type(self.value).__name__}"
            )


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)  # bool is a subclass of int


def _matches(declared: ExtraType, value: ExtraValue) -> bool:
    match declared:
        case ExtraType.STRING | ExtraType.URI | ExtraType.COMPONENT:
            return isinstance(value, str)
        case ExtraType.BOOLEAN:
            return isinstance(value, bool)
        case ExtraType.INT | ExtraType.LONG:
            return _is_int(value)
        case ExtraType.FLOAT:
            return isinstance(value, float)
        case ExtraType.INT_LIST:
            return isinstance(value, tuple) and all(_is_int(item) for item in value)
        case ExtraType.STRING_LIST:
            return isinstance(value, tuple) and all(isinstance(item, str) for item in value)
        case ExtraType.NULL:
            return value is None


@dataclass(frozen=True)
class IntentSpec:
    """An intent to send.

    At least one of `action`, `component` and `data_uri` is set. `data_uri` is not validated:
    fuzzed values are legitimate.
    """

    action: str | None = None
    component: ComponentName | None = None
    data_uri: str | None = None
    extras: tuple[IntentExtra, ...] = ()
    categories: tuple[str, ...] = ()
    flags: int = 0

    def __post_init__(self) -> None:
        if self.action is None and self.component is None and self.data_uri is None:
            raise InvariantViolation("an intent needs an action, a component or a data URI")
        keys = [extra.key for extra in self.extras]
        if len(set(keys)) != len(keys):
            raise InvariantViolation(f"the keys of the extras must be unique, got {keys!r}")
        if self.flags < 0:
            raise InvariantViolation(f"flags cannot be negative, got {self.flags}")
