# SPDX-License-Identifier: Apache-2.0
"""CrashOccurrence, CrashGroup and group_crashes (ADR-0048)."""

from datetime import UTC, datetime, timedelta

import pytest

from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource
from bombarda.domain.crash_facts import CrashFacts, TriggerClass
from bombarda.domain.crash_group import (
    STACKLESS_MERGE_WINDOW,
    CrashGroup,
    CrashOccurrence,
    add_occurrence,
    group_crashes,
)
from bombarda.domain.crash_signature import CrashSignature, SignaturePrecision
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.stack_trace import StackTrace

T0 = datetime(2026, 12, 8, 17, 38, 35, tzinfo=UTC)
NO_FACTS = CrashFacts(TriggerClass.UNKNOWN, during_startup=False, in_crash_loop=False)
NPE = "java.lang.NullPointerException"


def signature(
    *frames: str, error_type: str = NPE, kind: CrashKind = CrashKind.JAVA
) -> CrashSignature:
    precision = SignaturePrecision.FULL if frames else SignaturePrecision.MINIMAL
    return CrashSignature(kind, error_type, frames, precision)


def occurrence(
    event_id: str,
    seconds: float,
    *frames: str,
    error_type: str = NPE,
    kind: CrashKind = CrashKind.JAVA,
    package: str = "dev.bombarda.crashlab",
) -> CrashOccurrence:
    event = CrashEvent(
        id=event_id,
        kind=kind,
        package=PackageName(package),
        process=package,
        pid=100,
        occurred_at=T0 + timedelta(seconds=seconds),
        error_type=error_type,
        source=CrashSource.LOG_STREAM if frames else CrashSource.SYSTEM_EVENT,
        stack=StackTrace(error_type, None, ()) if frames else None,
        raw_report="",
    )
    return CrashOccurrence(
        event, signature(*frames, error_type=error_type, kind=kind), NO_FACTS, (), False
    )


def ids(group: CrashGroup) -> list[str]:
    return [o.event.id for o in group.occurrences]


class TestCrashOccurrence:
    def test_kind_matches_the_signature(self) -> None:
        java = occurrence("a", 0, "x.f")
        with pytest.raises(InvariantViolation, match="signature"):
            CrashOccurrence(java.event, signature("x.f", kind=CrashKind.ANR), NO_FACTS, (), False)

    def test_stackless(self) -> None:
        assert occurrence("a", 0).is_stackless
        assert not occurrence("a", 0, "x.f").is_stackless


class TestCrashGroup:
    def test_needs_an_occurrence(self) -> None:
        with pytest.raises(InvariantViolation, match="at least one"):
            CrashGroup(signature("x.f"), ())

    def test_rejects_another_digest(self) -> None:
        with pytest.raises(InvariantViolation, match="does not belong"):
            CrashGroup(signature("x.f"), (occurrence("a", 0, "x.f"), occurrence("b", 1, "x.g")))

    def test_needs_its_own_signature(self) -> None:
        with pytest.raises(InvariantViolation, match="its own signature"):
            CrashGroup(signature("x.f"), (occurrence("a", 0),))

    def test_holds_one_package(self) -> None:
        other = occurrence("b", 1, "x.f", package="com.example.other")
        with pytest.raises(InvariantViolation, match="one package"):
            CrashGroup(signature("x.f"), (occurrence("a", 0, "x.f"), other))

    def test_keeps_order(self) -> None:
        with pytest.raises(InvariantViolation, match="ordered"):
            CrashGroup(signature("x.f"), (occurrence("b", 1, "x.f"), occurrence("a", 0, "x.f")))

    def test_ids_are_unique(self) -> None:
        with pytest.raises(InvariantViolation, match="once"):
            CrashGroup(signature("x.f"), (occurrence("a", 0, "x.f"), occurrence("a", 0, "x.f")))

    def test_accepts_a_merged_stackless_occurrence(self) -> None:
        group = CrashGroup(signature("x.f"), (occurrence("a", 0, "x.f"), occurrence("b", 1)))
        assert ids(group) == ["a", "b"]
        assert group.package == PackageName("dev.bombarda.crashlab")

    @pytest.mark.parametrize(
        "stray",
        [
            occurrence("b", 1, error_type="java.lang.IllegalStateException"),
            occurrence("b", 1, error_type=NPE, kind=CrashKind.NON_FATAL),
        ],
    )
    def test_rejects_a_stackless_occurrence_of_another_crash(self, stray: CrashOccurrence) -> None:
        with pytest.raises(InvariantViolation, match="does not belong"):
            CrashGroup(signature("x.f"), (occurrence("a", 0, "x.f"), stray))

    def test_a_stackless_group_takes_no_merge(self) -> None:
        minimal = CrashGroup(signature(), (occurrence("a", 0),))
        assert ids(minimal.add(occurrence("b", 1))) == ["a", "b"]

    def test_add_keeps_order(self) -> None:
        group = CrashGroup(signature("x.f"), (occurrence("b", 5, "x.f"),))
        assert ids(group.add(occurrence("a", 1, "x.f"))) == ["a", "b"]


class TestGroupCrashes:
    def test_groups_by_digest(self) -> None:
        groups = group_crashes(
            [occurrence("a", 0, "x.f"), occurrence("b", 3, "x.g"), occurrence("c", 6, "x.f")]
        )
        assert [ids(g) for g in groups] == [["a", "c"], ["b"]]

    def test_empty(self) -> None:
        assert group_crashes([]) == ()

    def test_stackless_joins_the_traced_group_in_the_window(self) -> None:
        groups = group_crashes([occurrence("a", 0, "x.f"), occurrence("b", 2.5)])
        assert [ids(g) for g in groups] == [["a", "b"]]
        assert groups[0].signature == signature("x.f")

    def test_window_bounds_are_inclusive(self) -> None:
        window = STACKLESS_MERGE_WINDOW.total_seconds()
        inside = group_crashes([occurrence("a", 0, "x.f"), occurrence("b", window)])
        outside = group_crashes([occurrence("a", 0, "x.f"), occurrence("b", window + 0.001)])
        assert len(inside) == 1
        assert [ids(g) for g in outside] == [["a"], ["b"]]

    def test_stackless_before_the_traced_occurrence(self) -> None:
        groups = group_crashes([occurrence("a", 0), occurrence("b", 10, "x.f")])
        assert [ids(g) for g in groups] == [["a", "b"]]

    def test_ambiguous_stackless_stays_minimal(self) -> None:
        groups = group_crashes(
            [occurrence("a", 0, "x.f"), occurrence("b", 1, "x.g"), occurrence("c", 2)]
        )
        assert [ids(g) for g in groups] == [["a"], ["b"], ["c"]]
        assert groups[2].signature.precision is SignaturePrecision.MINIMAL

    def test_stackless_needs_the_same_error_type_and_kind(self) -> None:
        groups = group_crashes(
            [
                occurrence("a", 0, "x.f"),
                occurrence("b", 1, error_type="java.lang.IllegalStateException"),
                occurrence("c", 2, kind=CrashKind.NON_FATAL),
            ]
        )
        assert [ids(g) for g in groups] == [["a"], ["b"], ["c"]]

    def test_stackless_needs_the_same_package(self) -> None:
        groups = group_crashes(
            [occurrence("a", 0, "x.f"), occurrence("b", 1, package="com.example.other")]
        )
        assert [ids(g) for g in groups] == [["a"], ["b"]]

    def test_same_digest_in_two_packages_makes_two_groups(self) -> None:
        groups = group_crashes(
            [occurrence("a", 0, "x.f"), occurrence("b", 1, "x.f", package="com.example.other")]
        )
        assert [ids(g) for g in groups] == [["a"], ["b"]]

    def test_rejects_a_negative_window(self) -> None:
        with pytest.raises(InvariantViolation, match="negative"):
            group_crashes([], timedelta(seconds=-1))

    def test_rejects_a_crash_given_twice(self) -> None:
        with pytest.raises(InvariantViolation, match="only once"):
            group_crashes([occurrence("a", 0, "x.f"), occurrence("a", 0, "x.f")])


class TestAddOccurrence:
    def test_a_later_traced_crash_undoes_a_merge(self) -> None:
        groups = add_occurrence((), occurrence("a", 0, "x.f"))
        groups = add_occurrence(groups, occurrence("b", 1))
        assert [ids(g) for g in groups] == [["a", "b"]]
        groups = add_occurrence(groups, occurrence("c", 2, "x.g"))
        assert [ids(g) for g in groups] == [["a"], ["b"], ["c"]]
