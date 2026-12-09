# SPDX-License-Identifier: Apache-2.0
"""Test credentials: how they are held, written into text and masked out of it.

Real values never reach logs, the command history, reports or a model (ADR-0014, ADR-0021).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import Enum
from typing import NoReturn, final

from bombarda.domain.errors import InvariantViolation

_HIDDEN = "***"


@final
class Secret:
    """A value that never shows itself.

    Not a dataclass on purpose: `asdict()` and `fields()` would expose the value.
    """

    __slots__ = ("_value",)

    def __init__(self, value: str) -> None:
        if not value:
            raise InvariantViolation("a secret cannot be empty")
        self._value = value

    def reveal(self) -> str:
        """Return the value. Only for typing it on the device and for `mask_secrets`."""
        return self._value

    def __str__(self) -> str:
        return _HIDDEN

    def __repr__(self) -> str:
        return _HIDDEN

    def __format__(self, spec: str) -> str:
        return _HIDDEN

    def __reduce__(self) -> NoReturn:
        raise TypeError("a Secret cannot be pickled")

    def __copy__(self) -> "Secret":
        return self

    def __deepcopy__(self, memo: object) -> "Secret":
        return self


class Placeholder(Enum):
    """The name that stands for a secret wherever the value must not appear."""

    USERNAME = "{{username}}"
    PASSWORD = "{{password}}"


@dataclass(frozen=True)
class TextTemplate:
    """Text to type: literal strings and placeholders.

    It is structured and never parsed from a string, so a fuzz payload that contains
    `{{password}}` stays literal text.
    """

    parts: tuple[str | Placeholder, ...]


def mask_secrets(text: str, secrets: Mapping[Placeholder, Secret]) -> str:
    """Replace every exact occurrence of a configured value with its placeholder.

    Longer values go first, so a value that contains another one is replaced whole. The
    inserted placeholders are not searched again. Equal values take the placeholder that
    `Placeholder` declares first.
    """
    declared = list(Placeholder)
    ranked = sorted(
        secrets.items(),
        key=lambda item: (-len(item[1].reveal()), declared.index(item[0])),
    )
    parts: list[str | Placeholder] = [text]
    for placeholder, secret in ranked:
        value = secret.reveal()
        parts = [piece for part in parts for piece in _substitute(part, value, placeholder)]
    return "".join(part.value if isinstance(part, Placeholder) else part for part in parts)


def _substitute(
    part: str | Placeholder, value: str, placeholder: Placeholder
) -> list[str | Placeholder]:
    if isinstance(part, Placeholder):
        return [part]
    head, *tail = part.split(value)
    pieces: list[str | Placeholder] = [head]
    for rest in tail:
        pieces += [placeholder, rest]
    return pieces
