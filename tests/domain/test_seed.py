# SPDX-License-Identifier: Apache-2.0
"""Seed and its derivation."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.seed import Seed

SEEDS = st.integers(0, 2**63 - 1).map(Seed)


@pytest.mark.parametrize("value", [0, 2**63 - 1])
def test_seed_accepts_the_edges_of_the_range(value: int) -> None:
    assert Seed(value).value == value


@pytest.mark.parametrize("value", [-1, 2**63])
def test_seed_rejects_values_outside_the_range(value: int) -> None:
    with pytest.raises(InvariantViolation):
        Seed(value)


def test_derivation_is_pinned_across_releases() -> None:
    # The first 8 bytes of SHA-256("42:rotation"), reduced to the seed range. A change here
    # would break the replay of every recorded seed.
    assert Seed(42).derive("rotation") == Seed(4188029458795511391)


@given(SEEDS, st.text())
def test_derivation_is_deterministic(seed: Seed, label: str) -> None:
    assert seed.derive(label) == Seed(seed.value).derive(label)


@given(SEEDS, st.lists(st.text(), min_size=2, max_size=2, unique=True))
def test_different_labels_give_independent_streams(seed: Seed, labels: list[str]) -> None:
    first, second = labels

    assert seed.derive(first) != seed.derive(second)


@given(st.lists(SEEDS, min_size=2, max_size=2, unique=True), st.text())
def test_different_seeds_give_different_streams(seeds: list[Seed], label: str) -> None:
    first, second = seeds

    assert first.derive(label) != second.derive(label)
