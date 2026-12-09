# SPDX-License-Identifier: Apache-2.0
"""How a test session is configured: intensity, navigation and chaos vectors."""

from dataclasses import dataclass
from datetime import timedelta
from enum import Enum

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.seed import Seed


class ChaosVector(Enum):
    """A family of adversarial actions."""

    INPUT_FUZZING = "input_fuzzing"
    ROTATION = "rotation"
    INTENT_FUZZING_SAFE = "intent_fuzzing_safe"  # non-destructive
    INTENT_FUZZING_FULL = "intent_fuzzing_full"
    NETWORK = "network"
    PERMISSIONS = "permissions"
    PROCESS_KILL = "process_kill"
    CONCURRENCY = "concurrency"


_LIGHT_VECTORS = frozenset(
    {ChaosVector.INPUT_FUZZING, ChaosVector.ROTATION, ChaosVector.INTENT_FUZZING_SAFE}
)
_MAXIMA_VECTORS = _LIGHT_VECTORS | {
    ChaosVector.NETWORK,
    ChaosVector.PERMISSIONS,
    ChaosVector.PROCESS_KILL,
    ChaosVector.CONCURRENCY,
    ChaosVector.INTENT_FUZZING_FULL,
}


class IntensityProfile(Enum):
    """How hard a session pushes the app (ADR-0004)."""

    LIGHT = "light"
    MAXIMA = "maxima"

    @property
    def default_duration(self) -> timedelta:
        """Active time of a session that does not set its own (ADR-0010)."""
        return timedelta(minutes=3 if self is IntensityProfile.LIGHT else 30)

    @property
    def vectors(self) -> frozenset[ChaosVector]:
        """The chaos vectors the profile enables (ADR-0022)."""
        return _LIGHT_VECTORS if self is IntensityProfile.LIGHT else _MAXIMA_VECTORS


class NavigationMode(Enum):
    """How a session moves through the app (ADR-0004)."""

    LLM = "llm"  # the default
    BLIND = "blind"  # no LLM calls


@dataclass(frozen=True)
class SessionConfig:
    """The settings of one session.

    `active_duration` excludes setup and teardown (ADR-0010). `history_size` is the capacity
    of the command ring buffer (ADR-0011). There is no default model (ADR-0018).
    """

    intensity: IntensityProfile
    navigation: NavigationMode
    active_duration: timedelta
    seed: Seed
    history_size: int = 100
    model: str | None = None

    def __post_init__(self) -> None:
        if self.active_duration <= timedelta():
            raise InvariantViolation(
                f"the active duration must be positive, got {self.active_duration}"
            )
        if self.history_size < 1:
            raise InvariantViolation(f"the history size is at least 1, got {self.history_size}")
        if self.navigation is NavigationMode.LLM and not (self.model and self.model.strip()):
            raise InvariantViolation("LLM navigation needs a model; there is no default one")
