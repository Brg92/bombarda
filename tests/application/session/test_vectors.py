# SPDX-License-Identifier: Apache-2.0
"""The vectors of M3 and how a stressing pass takes turns, resumes and re-issues."""

from dataclasses import replace
from datetime import timedelta
from itertools import islice

import pytest

from bombarda.application.session.stressing import StressPlan
from bombarda.application.session.vectors import (
    IMPLEMENTED_VECTORS,
    IntentVector,
    Step,
    default_vectors,
)
from bombarda.domain.intent_fuzzing import fuzz_cases, pass_length
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import (
    ChaosVector,
    IntensityProfile,
    NavigationMode,
    SessionConfig,
)
from tests.fakes.dummy_app import DUMMY_APP
from tests.fakes.scripted_vector import INTENT, RESTART, ScriptedVector

SAFE = frozenset({ChaosVector.INTENT_FUZZING_SAFE})


def config(intensity: IntensityProfile) -> SessionConfig:
    return SessionConfig(intensity, NavigationMode.BLIND, timedelta(minutes=3), Seed(7))


def commands(vector: IntentVector, count: int) -> list[object]:
    steps = [vector.next() for _ in range(count)]
    return [step.command for step in steps if step is not None]


def test_light_runs_the_safe_intent_vector_and_maxima_both() -> None:
    assert {
        ChaosVector.INTENT_FUZZING_SAFE,
        ChaosVector.INTENT_FUZZING_FULL,
    } == IMPLEMENTED_VECTORS
    assert len(default_vectors(DUMMY_APP, config(IntensityProfile.LIGHT))) == 1
    light = IntentVector(DUMMY_APP, config(IntensityProfile.LIGHT), SAFE)
    maxima = IntentVector(DUMMY_APP, config(IntensityProfile.MAXIMA), IMPLEMENTED_VECTORS)
    assert maxima.coverage().total is not None
    assert light.coverage().total is not None
    assert maxima.coverage().total > light.coverage().total  # type: ignore[operator]


def test_the_intent_vector_gives_the_sequence_of_the_fuzzer_from_a_position() -> None:
    seed = Seed(7)
    given = islice(fuzz_cases(DUMMY_APP, seed, SAFE), 6)
    expected = [case.command for _, case in given]
    vector = IntentVector(DUMMY_APP, config(IntensityProfile.LIGHT), SAFE)

    assert commands(vector, 6) == expected

    vector.rewind(2)
    assert commands(vector, 2) == expected[2:4]


def test_coverage_tells_how_much_of_the_pass_was_tried_and_whether_it_was_passed() -> None:
    vector = IntentVector(DUMMY_APP, config(IntensityProfile.LIGHT), SAFE)
    length = pass_length(DUMMY_APP, SAFE)

    commands(vector, 10)
    assert (vector.coverage().tried, vector.coverage().random_phase) == (10, False)

    commands(vector, length)
    assert (vector.coverage().tried, vector.coverage().total) == (length, length)
    assert vector.coverage().random_phase


def test_coverage_keeps_the_furthest_position_after_a_rewind() -> None:
    vector = IntentVector(DUMMY_APP, config(IntensityProfile.LIGHT), SAFE)
    commands(vector, 10)

    vector.rewind(3)

    assert vector.coverage().tried == 10


def test_an_app_with_nothing_to_try_gives_no_vector_steps() -> None:
    nothing = IntentVector(
        replace(DUMMY_APP, entry_points=()), config(IntensityProfile.LIGHT), SAFE
    )

    assert nothing.next() is None


def test_a_plan_runs_a_finite_vector_to_its_end_and_then_has_nothing() -> None:
    plan = StressPlan([ScriptedVector([INTENT, RESTART, INTENT])])

    steps: list[bool] = []
    while (picked := plan.next()) is not None:
        steps.append(picked[1].command is None)

    assert steps == [False, True, False]
    assert plan.next() is None


def test_a_plan_with_no_vectors_has_nothing_to_try() -> None:
    assert StressPlan([]).next() is None


def test_vectors_take_turns() -> None:
    first, second = ScriptedVector([INTENT, INTENT]), ScriptedVector([INTENT, INTENT])
    second.name = "other"
    plan = StressPlan([first, second])

    order: list[str] = []
    while (picked := plan.next()) is not None:
        order.append(picked[0].name)

    assert order == ["scripted", "other", "scripted", "other"]


def test_a_disabled_vector_is_skipped_and_listed() -> None:
    vector = ScriptedVector([INTENT, INTENT])
    plan = StressPlan([vector])
    picked = plan.next()
    assert picked is not None

    plan.disable(picked[0])
    plan.disable(picked[0])

    assert plan.next() is None
    assert plan.disabled == ("scripted",)


def issue(plan: StressPlan, sequence: int) -> tuple[ScriptedVector, Step]:
    picked = plan.next()
    assert picked is not None
    vector, step = picked
    plan.issued(vector, step, sequence)
    assert isinstance(vector, ScriptedVector)
    return vector, step


def test_after_a_failure_everything_after_the_blamed_command_is_issued_again() -> None:
    vector = ScriptedVector([INTENT] * 5)
    plan = StressPlan([vector])
    for sequence in (1, 2, 3, 4):
        issue(plan, sequence)

    plan.after_failure(2, paced=False)

    assert vector.rewound == [2]
    assert issue(plan, 5)[1].position == 2
    assert issue(plan, 6)[1].position == 3
    # A second crash in the same range: nothing is given up because it was sent twice.
    plan.after_failure(5, paced=False)
    assert vector.rewound == [2, 3]


@pytest.mark.parametrize("resume_after", [2, None])
def test_a_failure_after_every_command_issues_nothing_again(resume_after: int | None) -> None:
    vector = ScriptedVector([INTENT] * 3)
    plan = StressPlan([vector])
    issue(plan, 1)
    issue(plan, 2)

    plan.after_failure(resume_after, paced=False)

    assert vector.rewound == []


def test_a_held_step_is_given_again() -> None:
    vector = ScriptedVector([INTENT] * 3)
    plan = StressPlan([vector])
    picked = plan.next()
    assert picked is not None

    plan.hold(*picked)

    assert plan.next() == picked


def test_a_held_step_that_a_failure_interrupts_is_not_lost() -> None:
    vector = ScriptedVector([INTENT] * 3)
    plan = StressPlan([vector])
    issue(plan, 1)
    picked = plan.next()
    assert picked is not None
    plan.hold(*picked)

    plan.after_failure(1, paced=False)

    assert issue(plan, 2)[1].position == 1


def test_a_searched_range_ends_at_the_last_command_sent_before_the_failure() -> None:
    vector = ScriptedVector([INTENT] * 6)
    plan = StressPlan([vector])
    for sequence in (1, 2, 3, 4):
        issue(plan, sequence)

    plan.after_failure(1, paced=True)

    paced = [plan.paced(*issue(plan, sequence)) for sequence in (5, 6, 7, 8)]
    assert paced == [True, True, True, False]


def test_a_spent_vector_has_steps_again_after_a_rewind() -> None:
    vector = ScriptedVector([INTENT, INTENT])
    plan = StressPlan([vector])
    issue(plan, 1)
    issue(plan, 2)
    assert plan.next() is None

    plan.after_failure(1, paced=False)

    assert plan.next() is not None
