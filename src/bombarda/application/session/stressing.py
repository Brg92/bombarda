# SPDX-License-Identifier: Apache-2.0
"""The pass of `STRESSING`: whose turn it is and what to send again (ADR-0056, ADR-0062)."""

from collections.abc import Sequence
from dataclasses import dataclass

from bombarda.application.session.vectors import Step, Vector, VectorCoverage

# How many commands are remembered to be sent again after a failure.
_MEMORY = 256


@dataclass(frozen=True)
class _Issued:
    vector: Vector
    position: int
    sequence: int


class StressPlan:
    """Takes turns among the vectors, and sends again what a dead process may have missed.

    After a failure every command sent after the blamed one is given again (§5.1). The blamed
    one is not, and it was sent since the latest launch, so each recovery moves forward.
    """

    def __init__(self, vectors: Sequence[Vector]) -> None:
        self._vectors = list(vectors)
        self._spent: set[str] = set()
        self._disabled: list[str] = []
        self._turn = 0
        self._issued: list[_Issued] = []
        self._held: tuple[Vector, Step] | None = None
        self._paced_until: dict[str, int] = {}

    @property
    def disabled(self) -> tuple[str, ...]:
        return tuple(self._disabled)

    def coverage(self) -> tuple[VectorCoverage, ...]:
        return tuple(vector.coverage() for vector in self._vectors)

    def next(self) -> tuple[Vector, Step] | None:
        """The held step, else the next step of the vector whose turn it is.

        `None` when no vector has any left.
        """
        if self._held is not None:
            held, self._held = self._held, None
            return held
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

    def hold(self, vector: Vector, step: Step) -> None:
        """Keep a step that cannot be sent yet: `next` gives it again."""
        self._held = (vector, step)

    def paced(self, vector: Vector, step: Step) -> bool:
        """Whether the step is in a range that is searched for the cause of a crash."""
        return step.position <= self._paced_until.get(vector.name, -1)

    def issued(self, vector: Vector, step: Step, sequence: int) -> None:
        self._issued.append(_Issued(vector, step.position, sequence))
        del self._issued[:-_MEMORY]

    def disable(self, vector: Vector) -> None:
        if vector.name not in self._disabled:
            self._disabled.append(vector.name)

    def after_failure(self, resume_after: int | None, *, paced: bool) -> None:
        """Rewind each vector to the first of its commands sent after `resume_after`.

        With `paced`, what was sent up to now is marked as a range to search.
        """
        if self._held is not None:  # never sent, so it is given again
            vector, step = self._held
            vector.rewind(step.position)
            self._held = None
        if resume_after is None:
            return
        late = [issued for issued in self._issued if issued.sequence > resume_after]
        positions: dict[str, tuple[Vector, list[int]]] = {}
        for issued in late:
            positions.setdefault(issued.vector.name, (issued.vector, []))[1].append(issued.position)
        for name, (vector, found) in positions.items():
            vector.rewind(min(found))
            self._spent.discard(name)
            if paced:
                self._paced_until[name] = max(max(found), self._paced_until.get(name, -1))
        self._issued = [issued for issued in self._issued if issued.sequence <= resume_after]
