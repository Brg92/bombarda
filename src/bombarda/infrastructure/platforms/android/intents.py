# SPDX-License-Identifier: Apache-2.0
"""Turning an intent into the arguments of `cmd activity`, and reading what it answers (ADR-0051).

Everything here is pure. The values of an intent are hostile by design, so nothing is joined
into a string in this module: the arguments leave as a list, and the transport quotes each one
(`shlex.quote`) when it builds the command for the device shell. What cannot be written for
`am` is refused with a one-line reason, which never holds the offending value.
"""

import math
import shlex

from bombarda.domain.intent import ComponentKind, ComponentName, ExtraType, IntentExtra, IntentSpec

# The quoted arguments of one command. The adb shell protocol and Binder have limits that differ
# by Android version; this is a start, to be measured on devices (M3-10).
MAX_ARGUMENTS_BYTES = 64 * 1024
_INT_LIMIT = 2**31
_LONG_LIMIT = 2**63
_REASON_LIMIT = 200
_FAILURE_STARTS = ("Error", "Exception", "Security exception", "java.lang.")
_FAILURE_MARKERS = ("app is in background", "Not found", "Can't find service")
_ECHOED = ("Starting", "Broadcasting")


class IntentRefused(Exception):
    """An intent that `am` cannot be given as it is: why, in one line, without its values."""


def intent_arguments(intent: IntentSpec) -> tuple[str, ...]:
    """The arguments that follow `cmd activity`: the subcommand, then the options of `am`.

    `start` for an activity, `start-service` for a service, `broadcast` for a receiver, and
    `start` for an intent with no component. No `-W` and no `-S`: the answer must not wait for
    an activity that may crash (ADR-0040), and restarting the app is the session's choice.
    """
    arguments = [_subcommand(intent.component)]
    if intent.component is not None:
        arguments += ["-n", _component(intent.component)]
    if intent.action is not None:
        arguments += ["-a", _text(intent.action, "the action")]
    if intent.data_uri is not None:
        arguments += ["-d", _text(intent.data_uri, "the data URI")]
    for category in intent.categories:
        arguments += ["-c", _text(category, "a category")]
    if intent.flags:
        if intent.flags >= _INT_LIMIT:
            raise IntentRefused("the flags do not fit in a signed 32-bit integer")
        arguments += ["-f", str(intent.flags)]
    for extra in intent.extras:
        arguments += _extra(extra)
    size = sum(len(shlex.quote(argument).encode()) + 1 for argument in arguments)
    if size > MAX_ARGUMENTS_BYTES:
        raise IntentRefused(
            f"the command is {size} bytes long, more than the {MAX_ARGUMENTS_BYTES} allowed"
        )
    return tuple(arguments)


def intent_failure(answer: str) -> str | None:
    """Why `cmd activity` did not deliver the intent, or `None` when it did.

    A refused start (`Error:`), an exception, a denied permission, an app in the background and
    an unknown component are failures; a warning that an activity was brought to the front is
    not. The lines that `am` echoes back from the intent are skipped: they hold its data.
    """
    failing: list[str] = []
    echoing = False
    for raw in answer.splitlines():
        line = raw.strip()
        if echoing:
            echoing = not line.endswith("}")
            continue
        if line.startswith(_ECHOED) and "Intent {" in line:
            echoing = not line.endswith("}")
            continue
        if line.startswith(_FAILURE_STARTS) or any(marker in line for marker in _FAILURE_MARKERS):
            failing.append(line)
    if not failing:
        return None
    reason = _one_line("; ".join(failing[:2]))
    return reason if len(reason) <= _REASON_LIMIT else reason[: _REASON_LIMIT - 1] + "…"


def _subcommand(component: ComponentName | None) -> str:
    if component is None:
        return "start"
    match component.kind:
        case ComponentKind.ACTIVITY:
            return "start"
        case ComponentKind.SERVICE:
            return "start-service"
        case ComponentKind.RECEIVER:
            return "broadcast"
        case ComponentKind.PROVIDER:
            raise IntentRefused("a content provider cannot be reached with `am`")


def _component(component: ComponentName) -> str:
    """`package/.Name` when the class is in the package, as `cmd package` prints it."""
    package, name = component.package.value, component.class_name
    shortened = name[len(package) :] if name.startswith(f"{package}.") else name
    return f"{_text(package, 'the package')}/{_text(shortened, 'the class')}"


def _text(value: str, what: str) -> str:
    """The value as an argument, or a refusal when a shell or `am` could not carry it."""
    if "\x00" in value:
        raise IntentRefused(f"{what} holds a NUL character")
    try:
        value.encode()
    except UnicodeEncodeError:
        raise IntentRefused(f"{what} cannot be encoded in UTF-8") from None
    return value


def _extra(extra: IntentExtra) -> list[str]:
    key = _text(extra.key, "an extra key")
    value = extra.value
    match extra.type:
        case ExtraType.NULL:
            return ["--esn", key]
        case ExtraType.STRING | ExtraType.URI | ExtraType.COMPONENT if isinstance(value, str):
            option = {ExtraType.STRING: "--es", ExtraType.URI: "--eu"}.get(extra.type, "--ecn")
            return [option, key, _text(value, "an extra value")]
        case ExtraType.BOOLEAN if isinstance(value, bool):
            return ["--ez", key, "true" if value else "false"]
        case ExtraType.INT if isinstance(value, int):
            return ["--ei", key, str(_number(value, _INT_LIMIT, "an int extra"))]
        case ExtraType.LONG if isinstance(value, int):
            return ["--el", key, str(_number(value, _LONG_LIMIT, "a long extra"))]
        case ExtraType.FLOAT if isinstance(value, float):
            if not math.isfinite(value):
                raise IntentRefused("a float extra is not finite")
            return ["--ef", key, repr(value)]
        case ExtraType.INT_LIST if isinstance(value, tuple):
            items = [_number(item, _INT_LIMIT, "an int list item") for item in value]  # pyright: ignore[reportArgumentType]
            if not items:
                raise IntentRefused("an empty list of ints cannot be written for `am`")
            return ["--eia", key, ",".join(map(str, items))]
        case ExtraType.STRING_LIST if isinstance(value, tuple):
            return ["--esa", key, _string_list(value)]  # pyright: ignore[reportArgumentType]
        case _:
            pass  # the value is not of the declared type
    raise IntentRefused("an extra does not hold the type it declares")


def _number(value: int, limit: int, what: str) -> int:
    if not -limit <= value < limit:
        raise IntentRefused(f"{what} is outside the range of its type")
    return value


def _string_list(items: tuple[str, ...]) -> str:
    """The items as `am` reads `--esa`: cut at each comma that no backslash precedes.

    A comma inside an item is written `\\,`. A last item that is empty or ends in a backslash
    cannot be told from the separator, so it is refused, as is a list with no item.
    """
    if not items:
        raise IntentRefused("an empty list of strings cannot be written for `am`")
    if not items[-1] or items[-1].endswith("\\"):
        raise IntentRefused("the last item of a list of strings is empty or ends in a backslash")
    return ",".join(_text(item, "a list item").replace(",", "\\,") for item in items)


def _one_line(text: str) -> str:
    """Escape what would break a message over lines or cannot be printed."""
    return "".join(
        character if character.isprintable() else character.encode("unicode_escape").decode()
        for character in text
    )
