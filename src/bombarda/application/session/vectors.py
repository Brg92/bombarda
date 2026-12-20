# SPDX-License-Identifier: Apache-2.0
"""The chaos vectors that exist in M3: what they give, where they stand, how they resume."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from typing import Protocol

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.commands import ActionCommand
from bombarda.domain.intent_fuzzing import FuzzCase, fuzz_cases, pass_length
from bombarda.domain.session_config import ChaosVector, SessionConfig

# The vectors with a generator in M3; the others of a profile are reported as not available yet.
IMPLEMENTED_VECTORS = frozenset({ChaosVector.INTENT_FUZZING_SAFE, ChaosVector.INTENT_FUZZING_FULL})


@dataclass(frozen=True)
class Step:
    """What a vector wants next: a command, or a restart of the app (T15)."""

    position: int
    command: ActionCommand | None  # `None` asks for a planned restart


@dataclass(frozen=True)
class VectorCoverage:
    """How far a vector got, for the summary.

    `total` is the length of the finite part of the sequence, and `tried` how many of its
    positions were reached; `random_phase` says that the endless part after it was reached.
    """

    name: str
    tried: int
    total: int | None
    random_phase: bool


class Vector(Protocol):
    """A source of commands that remembers where it stopped (state machine §2.3)."""

    name: str

    def next(self) -> Step | None:
        """The next step, or `None` when the vector has nothing left."""
        ...

    def rewind(self, position: int) -> None:
        """Give again the steps from `position` on."""
        ...

    def coverage(self) -> VectorCoverage: ...


class IntentVector:
    """Intent fuzzing: `fuzz_cases` of the enabled intent vectors, from a position (ADR-0051)."""

    name = "intent_fuzzing"

    def __init__(
        self, metadata: AppMetadata, config: SessionConfig, vectors: frozenset[ChaosVector]
    ) -> None:
        self._metadata = metadata
        self._config = config
        self._vectors = vectors
        self._length = pass_length(metadata, vectors)
        self._cases: Iterator[tuple[int, FuzzCase]] = self._from(0)
        self._reached = 0  # one past the highest position given

    def _from(self, position: int) -> Iterator[tuple[int, FuzzCase]]:
        return fuzz_cases(self._metadata, self._config.seed, self._vectors, start=position)

    def next(self) -> Step | None:
        given = next(self._cases, None)
        if given is None:
            return None
        position, case = given
        self._reached = max(self._reached, position + 1)
        return Step(position, case.command)

    def rewind(self, position: int) -> None:
        self._cases = self._from(position)

    def coverage(self) -> VectorCoverage:
        return VectorCoverage(
            self.name, min(self._reached, self._length), self._length, self._reached > self._length
        )


def default_vectors(metadata: AppMetadata, config: SessionConfig) -> Sequence[Vector]:
    """The vectors of the intensity profile that exist in M3: the intent fuzzer, when enabled."""
    enabled = config.intensity.vectors & IMPLEMENTED_VECTORS
    return [IntentVector(metadata, config, enabled)] if enabled else []
