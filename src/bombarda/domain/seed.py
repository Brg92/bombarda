# SPDX-License-Identifier: Apache-2.0
"""The seed that makes a session repeatable."""

import hashlib
from dataclasses import dataclass

from bombarda.domain.errors import InvariantViolation

_SEED_LIMIT = 2**63


@dataclass(frozen=True)
class Seed:
    """Seed of a random stream, with 0 <= value < 2**63."""

    value: int

    def __post_init__(self) -> None:
        if not 0 <= self.value < _SEED_LIMIT:
            raise InvariantViolation(f"a seed is in the range [0, 2**63), got {self.value}")

    def derive(self, label: str) -> "Seed":
        """Return the seed of the independent stream named by `label`.

        The result depends only on the value and the label: it is the same on every machine
        and Python version, which `hash()` does not guarantee.
        """
        digest = hashlib.sha256(f"{self.value}:{label}".encode()).digest()
        return Seed(int.from_bytes(digest[:8], "big") % _SEED_LIMIT)
