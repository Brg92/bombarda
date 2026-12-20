# SPDX-License-Identifier: Apache-2.0
"""The pass of `STRESSING`: whose turn it is, what to run again after a failure (ADR-0056)."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from bombarda.application.session.vectors import Step, Vector, VectorCoverage

# How many finished commands are remembered to be re-issued after a failure.
_MEMORY = 64


@dataclass(frozen=True)
class _Issued:
    vector: Vector
    position: int
    finished_at: datetime


class StressPlan:
    """Takes turns among the vectors, and re-issues once what a dead process may have missed.

    The commands that finished after a failure's `occurred_at` probably reached a dead process
    (§5.1): the vector gives them again, from the first such position. A position that was
    re-issued once is never re-issued again, so a command that always crashes cannot loop.
    """

    def __init__(self, vectors: Sequence[Vector]) -> None:
        self._vectors = list(vectors)
        self._spent: set[str] = set()
        self._disabled: list[str] = []
        self._turn = 0
        self._issued: list[_Issued] = []
        self._reissued: set[tuple[str, int]] = set()

    @property
    def disabled(self) -> tuple[str, ...]:
        return tuple(self._disabled)

    def coverage(self) -> tuple[VectorCoverage, ...]:
        return tuple(vector.coverage() for vector in self._vectors)

    def next(self) -> tuple[Vector, Step] | None:
        """The next step of the vector whose turn it is, or `None` when none has any left."""
        for offset in range(len(self._vectors)):
            index = (self._turn + offset) % len(self._vectors)
            vector = self._vectors[index]
            if vector.name in self._spent or vector.name in self._disabled:
                continue
            step = vector.next()
            if step is None:
                self._spent.add(vector.name)
                continue
            self._turn = index + 1
            return vector, step
        return None

    def issued(self, vector: Vector, step: Step, finished_at: datetime) -> None:
        self._issued.append(_Issued(vector, step.position, finished_at))
        del self._issued[:-_MEMORY]

    def disable(self, vector: Vector) -> None:
        if vector.name not in self._disabled:
            self._disabled.append(vector.name)

    def after_failure(self, occurred_at: datetime) -> None:
        """Rewind each vector to the first of its commands that finished after the failure."""
        first: dict[str, tuple[Vector, int]] = {}
        late: list[_Issued] = []
        for issued in self._issued:
            key = (issued.vector.name, issued.position)
            if issued.finished_at > occurred_at and key not in self._reissued:
                late.append(issued)
                known = first.get(issued.vector.name)
                if known is None or issued.position < known[1]:
                    first[issued.vector.name] = (issued.vector, issued.position)
        for issued in late:
            self._reissued.add((issued.vector.name, issued.position))
        for vector, position in first.values():
            vector.rewind(position)
            self._spent.discard(vector.name)
        self._issued = [i for i in self._issued if i not in late]
