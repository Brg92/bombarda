# SPDX-License-Identifier: Apache-2.0
"""Compares what two sessions of one seed sent (ADR-0061)."""

from collections.abc import Hashable, Iterable, Sequence
from typing import TypeVar

_Item = TypeVar("_Item", bound=Hashable)


def distinct_in_order(items: Iterable[_Item]) -> list[_Item]:
    """Each item once, where it was first seen."""
    return list(dict.fromkeys(items))


def first_difference(one: Sequence[object], other: Sequence[object]) -> int | None:
    """The first position at which the two differ, over their common length."""
    for position, (left, right) in enumerate(zip(one, other, strict=False)):
        if left != right:
            return position
    return None
