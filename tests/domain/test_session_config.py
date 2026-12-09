# SPDX-License-Identifier: Apache-2.0
"""IntensityProfile, NavigationMode, ChaosVector and SessionConfig."""

from datetime import timedelta

import pytest

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import (
    ChaosVector,
    IntensityProfile,
    NavigationMode,
    SessionConfig,
)


def make_config(
    *,
    navigation: NavigationMode = NavigationMode.BLIND,
    active_duration: timedelta = timedelta(minutes=3),
    history_size: int = 100,
    model: str | None = None,
) -> SessionConfig:
    return SessionConfig(
        intensity=IntensityProfile.LIGHT,
        navigation=navigation,
        active_duration=active_duration,
        seed=Seed(1),
        history_size=history_size,
        model=model,
    )


def test_default_durations() -> None:
    assert IntensityProfile.LIGHT.default_duration == timedelta(minutes=3)
    assert IntensityProfile.MAXIMA.default_duration == timedelta(minutes=30)


def test_light_vectors() -> None:
    assert IntensityProfile.LIGHT.vectors == {
        ChaosVector.INPUT_FUZZING,
        ChaosVector.ROTATION,
        ChaosVector.INTENT_FUZZING_SAFE,
    }


def test_maxima_enables_every_vector() -> None:
    assert IntensityProfile.MAXIMA.vectors == set(ChaosVector)


def test_history_keeps_100_commands_and_no_model_is_preselected() -> None:
    config = SessionConfig(
        intensity=IntensityProfile.LIGHT,
        navigation=NavigationMode.BLIND,
        active_duration=timedelta(minutes=3),
        seed=Seed(1),
    )

    assert config.history_size == 100
    assert config.model is None


def test_active_duration_is_positive() -> None:
    smallest = timedelta(microseconds=1)

    assert make_config(active_duration=smallest).active_duration == smallest
    with pytest.raises(InvariantViolation):
        make_config(active_duration=timedelta())


def test_history_size_is_at_least_one() -> None:
    assert make_config(history_size=1).history_size == 1
    with pytest.raises(InvariantViolation):
        make_config(history_size=0)


def test_llm_navigation_takes_a_model() -> None:
    assert make_config(navigation=NavigationMode.LLM, model="m").model == "m"


@pytest.mark.parametrize("model", [None, "", " ", "\t\n"])
def test_llm_navigation_needs_a_model(model: str | None) -> None:
    with pytest.raises(InvariantViolation):
        make_config(navigation=NavigationMode.LLM, model=model)


@pytest.mark.parametrize("model", [None, "m"])
def test_blind_navigation_works_with_or_without_a_model(model: str | None) -> None:
    assert make_config(navigation=NavigationMode.BLIND, model=model).model == model
