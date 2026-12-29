# SPDX-License-Identifier: Apache-2.0
"""CrashFacts and classify (ADR-0020), and the severity of occurrences and groups."""

from dataclasses import replace
from datetime import timedelta
from itertools import product

import pytest

from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import BackCommand
from bombarda.domain.crash import CrashKind, Severity
from bombarda.domain.crash_facts import CrashFacts, TriggerClass, classify
from bombarda.domain.crash_group import CrashGroup, CrashOccurrence
from bombarda.domain.errors import InvariantViolation
from tests.domain.test_crash_group import NO_FACTS, T0, occurrence

FAILURES = (CrashKind.JAVA, CrashKind.NATIVE, CrashKind.ANR)


def facts(
    trigger: TriggerClass = TriggerClass.USER_FLOW,
    *,
    startup: bool = False,
    loop: bool = False,
) -> CrashFacts:
    return CrashFacts(trigger, during_startup=startup, in_crash_loop=loop)


@pytest.mark.parametrize("kind", [CrashKind.NON_FATAL, CrashKind.STRICT_MODE])
@pytest.mark.parametrize("startup", [False, True])
def test_a_logged_exception_is_low_even_at_startup(kind: CrashKind, startup: bool) -> None:
    assert classify(kind, facts(startup=startup, loop=startup)) is Severity.LOW


@pytest.mark.parametrize("trigger", list(TriggerClass))
def test_a_native_crash_is_critical(trigger: TriggerClass) -> None:
    assert classify(CrashKind.NATIVE, facts(trigger)) is Severity.CRITICAL


def test_an_anr_is_medium_even_at_startup() -> None:
    assert classify(CrashKind.ANR, facts(startup=True, loop=True)) is Severity.MEDIUM


@pytest.mark.parametrize(
    ("startup", "loop"),
    [(True, False), (False, True), (True, True)],
)
def test_a_java_crash_at_startup_or_in_a_loop_is_critical(startup: bool, loop: bool) -> None:
    given = facts(TriggerClass.EXTERNAL_INTENT, startup=startup, loop=loop)
    assert classify(CrashKind.JAVA, given) is Severity.CRITICAL


def test_a_java_crash_after_an_intent_is_medium() -> None:
    assert classify(CrashKind.JAVA, facts(TriggerClass.EXTERNAL_INTENT)) is Severity.MEDIUM


@pytest.mark.parametrize("trigger", [TriggerClass.USER_FLOW, TriggerClass.UNKNOWN])
def test_any_other_java_crash_is_high(trigger: TriggerClass) -> None:
    assert classify(CrashKind.JAVA, facts(trigger)) is Severity.HIGH


def test_every_combination_has_a_severity_that_never_falls_below_low() -> None:
    for kind, trigger, startup, loop in product(
        CrashKind, TriggerClass, (False, True), (False, True)
    ):
        assert classify(kind, facts(trigger, startup=startup, loop=loop)) >= Severity.LOW


def with_facts(given: CrashFacts, event_id: str = "a", seconds: float = 0) -> CrashOccurrence:
    return replace(occurrence(event_id, seconds, "x.f"), facts=given)


def test_an_occurrence_has_the_severity_of_its_kind_and_facts() -> None:
    assert with_facts(facts()).severity is Severity.HIGH
    assert with_facts(facts(startup=True)).severity is Severity.CRITICAL


def test_a_group_has_the_worst_severity_of_its_occurrences() -> None:
    first = with_facts(facts(TriggerClass.EXTERNAL_INTENT), "a", 0)
    second = with_facts(facts(startup=True), "b", 5)

    assert CrashGroup(first.signature, (first,)).severity is Severity.MEDIUM
    assert CrashGroup(first.signature, (first, second)).severity is Severity.CRITICAL


def executed(sequence: int, started: float) -> ExecutedCommand:
    start = T0 + timedelta(seconds=started)
    return ExecutedCommand(sequence, BackCommand(), start, start, CommandResult(CommandStatus.DONE))


def test_the_history_of_an_occurrence_is_ordered_and_not_after_the_crash() -> None:
    base = occurrence("a", 10, "x.f")

    ok = replace(base, history=(executed(1, 1), executed(2, 10)), history_truncated=True)
    assert ok.history_truncated

    with pytest.raises(InvariantViolation, match="ordered"):
        replace(base, history=(executed(2, 1), executed(1, 2)))
    with pytest.raises(InvariantViolation, match="after it"):
        replace(base, history=(executed(1, 11),))


def test_no_facts_is_unknown_and_not_critical() -> None:
    assert classify(CrashKind.JAVA, NO_FACTS) is Severity.HIGH


def test_an_occurrence_is_blamed_on_a_command_of_its_history() -> None:
    base = replace(occurrence("a", 10, "x.f"), history=(executed(1, 1),), history_truncated=False)

    assert replace(base, blamed=1).blamed == 1
    with pytest.raises(InvariantViolation, match="blamed"):
        replace(base, blamed=2)
