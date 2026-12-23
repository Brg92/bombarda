# SPDX-License-Identifier: Apache-2.0
"""The summary at the end of a run (ADR-0057)."""

import re
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from random import Random

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.application.session.outcome import SessionOutcome
from bombarda.application.session.vectors import VectorCoverage
from bombarda.cli.render import render_run_summary
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.command_history import CommandRingBuffer, ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import BackCommand
from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource
from bombarda.domain.crash_facts import CrashFacts, TriggerClass
from bombarda.domain.crash_group import CrashGroup, CrashOccurrence
from bombarda.domain.crash_signature import CrashSignature, SignaturePrecision
from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.events import CrashStreamGap, EndReason, SessionEnded
from bombarda.domain.identity import DeviceId, PackageName, SessionId
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import (
    ChaosVector,
    IntensityProfile,
    NavigationMode,
    SessionConfig,
)
from bombarda.domain.session_context import SessionContext
from bombarda.domain.stack_trace import StackTrace
from bombarda.domain.ui_stack import UiStack
from tests.application.session.test_outcome import outcome as an_outcome
from tests.domain.test_crash_group import NO_FACTS

T0 = datetime(2026, 12, 8, 17, 38, 35, tzinfo=UTC)
TARGET = "com.example.app"
CONFIG = SessionConfig(
    IntensityProfile.LIGHT, NavigationMode.BLIND, timedelta(minutes=3), Seed(1234567890)
)
DEVICE = DeviceInfo(
    DeviceId("emulator-5554"), DeviceKind.VIRTUAL, DeviceLink.LOCAL, "sdk", 34, False, ("x86_64",)
)
APP = AppMetadata(
    PackageName(TARGET),
    "1.0",
    1,
    34,
    True,
    (),
    (),
    frozenset({UiStack.VIEWS}),
    (),
    ("com.example",),
)


def context(
    history: CommandRingBuffer | None = None, app: AppMetadata | None = APP
) -> SessionContext:
    return SessionContext(
        id=SessionId("session-1"),
        config=CONFIG,
        device=DEVICE,
        secrets={},
        history=history or CommandRingBuffer.empty(CONFIG.history_size),
        app=app,
    )


def ended(
    reason: EndReason = EndReason.TIMEOUT,
    *,
    setup: timedelta = timedelta(seconds=42),
    active: timedelta = timedelta(minutes=3),
    total: timedelta | None = None,
) -> SessionEnded:
    return SessionEnded(SessionId("session-1"), T0, reason, setup, active, total or setup + active)


def outcome_of(end: SessionEnded) -> SessionOutcome:
    """The outcome of the session that `end` closed, with no commands and nothing to note."""
    return replace(
        an_outcome(end.reason, executed=0),
        setup_time=end.setup_time,
        active_time=end.active_time,
        total_time=end.total_time,
    )


def summary(
    *,
    reason: EndReason = EndReason.TIMEOUT,
    groups: Sequence[CrashGroup] = (),
    gaps: Sequence[CrashStreamGap] = (),
    ctx: SessionContext | None = None,
    outcome: SessionOutcome | None = None,
    **durations: timedelta,
) -> list[str]:
    state = replace(ctx or context(), crashes=tuple(groups), gaps=tuple(gaps))
    end = ended(reason, **durations)
    text = render_run_summary(state, end, outcome or outcome_of(end))
    return text.split("\n")


def command(sequence: int) -> ExecutedCommand:
    return ExecutedCommand(
        sequence,
        BackCommand(),
        T0 + timedelta(seconds=sequence),
        T0 + timedelta(seconds=sequence, milliseconds=100),
        CommandResult(CommandStatus.DONE),
    )


def group(
    kind: CrashKind = CrashKind.JAVA,
    error_type: str = "java.lang.NullPointerException",
    *frames: str,
    seconds: float = 0,
    count: int = 1,
    package: str = TARGET,
    source: CrashSource | None = None,
    message: str | None = None,
    raw_report: str = "",
    facts: CrashFacts = NO_FACTS,
) -> CrashGroup:
    """One finding of `count` occurrences; with no frames its signature is minimal."""
    precision = SignaturePrecision.FULL if frames else SignaturePrecision.MINIMAL
    signature = CrashSignature(kind, error_type, frames, precision)
    source = source or (CrashSource.LOG_STREAM if frames else CrashSource.SYSTEM_EVENT)
    stack = StackTrace(error_type, message, ()) if source is CrashSource.LOG_STREAM else None
    occurrences = tuple(
        CrashOccurrence(
            CrashEvent(
                id=f"{error_type}-{package}-{seconds}-{index}",
                kind=kind,
                package=PackageName(package),
                process=package,
                pid=100,
                occurred_at=T0 + timedelta(seconds=seconds + index),
                error_type=error_type,
                source=source,
                stack=stack,
                raw_report=raw_report,
            ),
            signature,
            facts,
            (),
            False,
        )
        for index in range(count)
    )
    return CrashGroup(signature, occurrences)


def findings(*groups: CrashGroup, **keywords: object) -> list[str]:
    """The lines of the summary between the header and the seed."""
    return summary(groups=groups, **keywords)[3:-1]  # pyright: ignore[reportArgumentType]


class TestEndReason:
    @pytest.mark.parametrize(
        ("reason", "words"),
        [
            (EndReason.TIMEOUT, "active time used up"),
            (EndReason.EXHAUSTED, "nothing left to try"),
            (EndReason.CRASH_LOOP, "the app can no longer be restarted"),
            (EndReason.INTERRUPTED, "interrupted"),
            (EndReason.ERROR, "stopped by an error"),
        ],
    )
    def test_each_reason_is_said_in_words(self, reason: EndReason, words: str) -> None:
        assert summary(reason=reason)[0] == f"Session ended: {words}"


class TestTime:
    def test_the_three_durations_are_shown(self) -> None:
        assert summary()[1] == "Time:       active 3 min 00 s, setup 42 s, total 3 min 42 s"

    def test_a_zero_duration_is_zero_seconds(self) -> None:
        zero = timedelta()
        line = summary(setup=zero, active=zero)[1]
        assert line == "Time:       active 0 s, setup 0 s, total 0 s"

    def test_hours_are_shown_with_padded_minutes_and_seconds(self) -> None:
        line = summary(setup=timedelta(seconds=5), active=timedelta(hours=1, minutes=2, seconds=5))[
            1
        ]
        assert line == "Time:       active 1 h 02 min 05 s, setup 5 s, total 1 h 02 min 10 s"

    def test_exact_hours_keep_their_zeros(self) -> None:
        line = summary(setup=timedelta(), active=timedelta(hours=2))[1]
        assert line == "Time:       active 2 h 00 min 00 s, setup 0 s, total 2 h 00 min 00 s"

    def test_a_longer_total_than_the_sum_is_shown_as_given(self) -> None:
        line = summary(total=timedelta(minutes=5))[1]
        assert line.endswith("total 5 min 00 s")

    def test_fractions_of_a_second_are_rounded_down(self) -> None:
        line = summary(
            setup=timedelta(milliseconds=400),
            active=timedelta(seconds=59, milliseconds=500),
            total=timedelta(seconds=60, milliseconds=200),
        )[1]
        assert line == "Time:       active 59 s, setup 0 s, total 1 min 00 s"


def test_the_reason_and_the_durations_are_those_of_the_event_that_ended_the_session() -> None:
    end = ended(EndReason.EXHAUSTED)
    lines = render_run_summary(context(), end, outcome_of(end)).split("\n")
    assert lines[:2] == [
        "Session ended: nothing left to try",
        "Time:       active 3 min 00 s, setup 42 s, total 3 min 42 s",
    ]


class TestCommands:
    def test_none_executed(self) -> None:
        assert summary()[2] == "Commands:   0 executed"

    def test_the_count_is_the_one_of_the_outcome_not_the_history(self) -> None:
        history = CommandRingBuffer.empty(CONFIG.history_size).append(command(0))
        given = replace(outcome_of(ended()), executed_commands=981)
        assert summary(ctx=context(history), outcome=given)[2] == "Commands:   981 executed"


class TestTotals:
    def test_no_finding(self) -> None:
        assert findings() == ["Findings:   No crashes or ANRs found"]

    def test_one_failure_is_singular(self) -> None:
        line = findings(group(CrashKind.JAVA, "E", "a.B.c"))[0]
        assert line == "Findings:   1 distinct crash or ANR (1 Java; 1 occurrence)"

    def test_failures_are_counted_by_kind(self) -> None:
        line = findings(
            group(CrashKind.JAVA, "A", "a.B.c"),
            group(CrashKind.JAVA, "B", "a.B.d"),
            group(CrashKind.NATIVE, "SIGSEGV", "libx.so.f"),
            group(CrashKind.ANR, "Input dispatching timed out"),
        )[0]
        assert line == (
            "Findings:   4 distinct crashes and ANRs (2 Java, 1 native, 1 ANR; 4 occurrences)"
        )

    def test_low_findings_are_counted_apart(self) -> None:
        line = findings(
            group(CrashKind.JAVA, "A", "a.B.c"),
            group(CrashKind.NON_FATAL, "B", "a.B.d"),
            group(CrashKind.STRICT_MODE, "C", "a.B.e"),
        )[0]
        assert line == (
            "Findings:   1 distinct crash or ANR (1 Java; 1 occurrence), 2 low (2 occurrences)"
        )

    def test_only_low_findings_say_so_after_the_empty_count(self) -> None:
        line = findings(group(CrashKind.STRICT_MODE, "DiskReadViolation", "a.B.c"))[0]
        assert line == "Findings:   No crashes or ANRs found, 1 low (1 occurrence)"

    def test_the_occurrences_are_those_of_the_lines_below(self) -> None:
        lines = findings(
            group(CrashKind.JAVA, "A", "a.B.c", count=4),
            group(CrashKind.ANR, "B", count=2, seconds=5),
            group(CrashKind.STRICT_MODE, "C", "a.B.d", count=3),
        )
        assert lines[0] == (
            "Findings:   2 distinct crashes and ANRs (1 Java, 1 ANR; 6 occurrences), "
            "1 low (3 occurrences)"
        )
        assert [line[-2:] for line in lines[1::2]] == ["\u00d74", "\u00d72", "\u00d73"]


class TestFindingLines:
    def test_a_finding_has_a_line_and_its_top_frame(self) -> None:
        lines = findings(group(CrashKind.JAVA, "java.lang.IllegalStateException", "a.B.c", "a.B.d"))
        assert lines[1:] == [
            "  1. HIGH      java  java.lang.IllegalStateException  \u00d71",
            "      a.B.c",
        ]

    def test_a_low_finding_has_the_columns_of_a_failure(self) -> None:
        lines = findings(
            group(CrashKind.JAVA, "A", "a.B.c"), group(CrashKind.STRICT_MODE, "B", "a.B.d")
        )
        assert [line.split()[:2] for line in lines[1::2]] == [["1.", "HIGH"], ["2.", "LOW"]]

    def test_the_count_of_occurrences_is_shown(self) -> None:
        assert findings(group(CrashKind.JAVA, "E", "a.B.c", count=4))[1].endswith("\u00d74")

    @pytest.mark.parametrize(
        ("kind", "facts", "severity"),
        [
            (CrashKind.NATIVE, NO_FACTS, "CRITICAL"),
            (CrashKind.JAVA, NO_FACTS, "HIGH    "),
            (CrashKind.JAVA, CrashFacts(TriggerClass.EXTERNAL_INTENT, False, False), "MEDIUM  "),
            (CrashKind.STRICT_MODE, NO_FACTS, "LOW     "),
        ],
    )
    def test_a_finding_starts_with_the_severity_of_its_group(
        self, kind: CrashKind, facts: CrashFacts, severity: str
    ) -> None:
        line = findings(group(kind, "E", "a.B.c", facts=facts))[1]
        assert line.startswith(f"  1. {severity}  {kind.value}  E")

    def test_the_worst_failures_come_first_and_time_breaks_a_tie(self) -> None:
        intent = CrashFacts(TriggerClass.EXTERNAL_INTENT, False, False)
        lines = findings(
            group(CrashKind.JAVA, "MediumLate", "a.B.c", seconds=20, facts=intent),
            group(CrashKind.JAVA, "High", "a.B.d", seconds=30),
            group(CrashKind.ANR, "MediumEarly", seconds=10),
            group(CrashKind.NATIVE, "SIGSEGV", "libx.so.f", seconds=40),
        )
        assert [line.split()[3] for line in lines[1::2]] == [
            "SIGSEGV",
            "High",
            "MediumEarly",
            "MediumLate",
        ]

    def test_failures_come_before_low_findings_then_by_time(self) -> None:
        lines = findings(
            group(CrashKind.STRICT_MODE, "Early", "a.B.c", seconds=1),
            group(CrashKind.ANR, "Third", seconds=30),
            group(CrashKind.JAVA, "First", "a.B.d", seconds=10),
            group(CrashKind.NON_FATAL, "Late", "a.B.e", seconds=40),
        )
        # Each finding takes two lines, after the one of the totals.
        assert [line.split()[3] for line in lines[1::2]] == ["First", "Third", "Early", "Late"]

    def test_the_numbers_run_through_both_blocks(self) -> None:
        lines = findings(
            group(CrashKind.JAVA, "A", "a.B.c"), group(CrashKind.STRICT_MODE, "B", "a.B.d")
        )
        assert [line[:5] for line in lines[1::2]] == ["  1. ", "  2. "]

    def test_the_order_does_not_depend_on_the_input_order(self) -> None:
        one = group(CrashKind.JAVA, "A", "a.B.c", seconds=1)
        two = group(CrashKind.JAVA, "B", "a.B.d", seconds=1)
        assert findings(one, two) == findings(two, one)

    def test_a_crash_of_the_target_does_not_show_its_package(self) -> None:
        assert "[" not in findings(group(CrashKind.JAVA, "E", "a.B.c"))[1]

    def test_a_crash_of_another_package_shows_it(self) -> None:
        line = findings(group(CrashKind.JAVA, "E", "a.B.c", package="com.other.app"))[1]
        assert line.endswith("  [com.other.app]")

    def test_without_an_app_every_package_is_shown(self) -> None:
        text = summary(groups=[group(CrashKind.JAVA, "E", "a.B.c")], ctx=context(app=None))
        assert text[4].endswith(f"  [{TARGET}]")

    def test_a_signature_known_from_system_records_only_has_no_stack(self) -> None:
        lines = findings(group(CrashKind.JAVA, "java.lang.Error"))
        assert lines[2] == "      no stack (known from system records only)"

    def test_a_stackless_report_read_from_the_log_is_not_called_a_system_record(self) -> None:
        lines = findings(group(CrashKind.ANR, "Broadcast of Intent", source=CrashSource.LOG_STREAM))
        assert lines[2] == "      no stack"


class TestNothingPrivate:
    def test_messages_and_raw_reports_are_never_printed(self) -> None:
        marker = "SECRET-MARKER-42"
        text = "\n".join(
            summary(
                groups=[
                    group(
                        CrashKind.JAVA,
                        "E",
                        "a.B.c",
                        message=f"user {marker}",
                        raw_report=f"E AndroidRuntime: {marker}",
                    )
                ]
            )
        )
        assert marker not in text

    def test_no_instant_of_the_device_clock_is_printed(self) -> None:
        text = "\n".join(summary(groups=[group(CrashKind.JAVA, "E", "a.B.c")]))
        assert "2026" not in text
        assert "17:38" not in text


# A lone surrogate is left out: a signature cannot be hashed with one, so it never reaches a group.
HOSTILE = [
    "\x1b[2J",
    "a\rb",
    "a\nForged: line",
    "nul\x00",
    "a\u2028b",
    "\u202eevil",
]


class TestEscaping:
    @pytest.mark.parametrize("text", HOSTILE)
    def test_an_error_type_stays_on_its_line_and_printable(self, text: str) -> None:
        lines = findings(group(CrashKind.JAVA, f"E{text}", "a.B.c"))
        assert len(lines) == 3
        assert all(line.isprintable() for line in lines)
        assert lines[1].startswith("  1. HIGH      java  E")

    @pytest.mark.parametrize("text", HOSTILE)
    def test_a_frame_stays_on_its_line_and_printable(self, text: str) -> None:
        lines = findings(group(CrashKind.JAVA, "E", f"a.B{text}"))
        assert len(lines) == 3
        assert all(line.isprintable() for line in lines)

    def test_a_forged_line_is_written_as_an_escape(self) -> None:
        line = findings(group(CrashKind.JAVA, "E\nSeed: 0", "a.B.c"))[1]
        assert "E\\nSeed: 0" in line


def gap(start: float, end: float, reconciled: int = 0) -> CrashStreamGap:
    return CrashStreamGap(
        SessionId("session-1"),
        T0,
        T0 + timedelta(seconds=start),
        T0 + timedelta(seconds=end),
        reconciled,
    )


class TestNotes:
    @pytest.mark.parametrize("reason", [EndReason.TIMEOUT, EndReason.EXHAUSTED])
    def test_a_session_that_ended_normally_has_no_note(self, reason: EndReason) -> None:
        assert findings(reason=reason) == ["Findings:   No crashes or ANRs found"]

    def test_a_crash_loop_says_that_the_app_may_no_longer_start(self) -> None:
        assert findings(reason=EndReason.CRASH_LOOP)[1:] == [
            "Note: the app may no longer start: its data was not cleared"
        ]

    def test_an_interrupted_session_says_where_the_findings_stop(self) -> None:
        assert findings(reason=EndReason.INTERRUPTED)[1:] == [
            "Note: the findings are those up to the interruption"
        ]

    def test_a_session_that_failed_says_where_the_findings_stop(self) -> None:
        assert findings(reason=EndReason.ERROR)[1:] == [
            "Note: the findings are those up to the error"
        ]

    def test_a_gap_says_that_crashes_may_be_missing(self) -> None:
        lines = findings(gaps=[gap(10, 13.9, reconciled=1)])
        assert lines[1:] == [
            "Capture gaps: 1 (longest 3 s, 1 crash recovered); crashes may be missing"
        ]

    def test_gaps_are_counted_with_the_longest_and_the_crashes_recovered(self) -> None:
        lines = findings(gaps=[gap(0, 2, 2), gap(5, 70, 0), gap(80, 81, 3)])
        assert lines[1] == (
            "Capture gaps: 3 (longest 1 min 05 s, 5 crashes recovered); crashes may be missing"
        )

    def test_no_crash_recovered(self) -> None:
        assert "0 crashes recovered" in findings(gaps=[gap(0, 1)])[1]

    def test_the_notes_come_after_the_findings(self) -> None:
        lines = findings(
            group(CrashKind.JAVA, "E", "a.B.c"), reason=EndReason.CRASH_LOOP, gaps=[gap(0, 1)]
        )
        assert [line[:4] for line in lines] == ["Find", "  1.", "    ", "Note", "Capt"]


def noted(**changes: object) -> list[str]:
    """The note lines of a summary whose outcome differs from a plain one by `changes`."""
    given = replace(outcome_of(ended()), **changes)  # pyright: ignore[reportArgumentType]
    return findings(outcome=given)[1:]


class TestCoverage:
    def test_nothing_to_say_adds_no_line(self) -> None:
        assert noted() == []

    @pytest.mark.parametrize(
        ("coverage", "words"),
        [
            (VectorCoverage("intent_fuzzing", 120, 981, False), "intent_fuzzing 120 of 981"),
            (VectorCoverage("intent_fuzzing", 120, None, False), "intent_fuzzing 120 tried"),
            (
                VectorCoverage("intent_fuzzing", 981, 981, True),
                "intent_fuzzing 981 of 981, then random",
            ),
        ],
    )
    def test_how_far_a_vector_got(self, coverage: VectorCoverage, words: str) -> None:
        assert noted(coverage=(coverage,)) == [f"Coverage: {words}"]

    def test_each_vector_has_its_entry(self) -> None:
        coverage = (VectorCoverage("a", 1, 2, False), VectorCoverage("b", 3, None, False))
        assert noted(coverage=coverage) == ["Coverage: a 1 of 2; b 3 tried"]

    def test_vectors_not_available_yet_are_named_in_order(self) -> None:
        unavailable = (ChaosVector.INPUT_FUZZING, ChaosVector.ROTATION)
        assert noted(unavailable_vectors=unavailable) == [
            "Not available yet: input_fuzzing, rotation"
        ]

    def test_disabled_vectors_point_to_the_log(self) -> None:
        assert noted(disabled_vectors=("a", "b\nSeed: 0")) == [
            "Disabled: a, b\\nSeed: 0 (an unsupported command; see the log)"
        ]

    def test_refused_intents(self) -> None:
        assert noted(refused_intents=14) == ["Refused intents: 14"]

    def test_refused_intents_with_the_services_among_them(self) -> None:
        assert noted(refused_intents=14, refused_service_intents=3) == [
            "Refused intents: 14 (3 to services)"
        ]


class TestErrorAndAllowance:
    def test_the_error_of_a_failed_session_is_escaped_onto_one_line(self) -> None:
        end = ended(EndReason.ERROR)
        given = replace(outcome_of(end), error="adb\n\x1b[2Jlost")
        lines = findings(reason=EndReason.ERROR, outcome=given)
        assert lines[-1] == "Note: the session failed: adb\\n\\x1b[2Jlost"
        assert all(line.isprintable() for line in lines)

    def test_an_error_is_only_said_for_a_session_that_ended_on_one(self) -> None:
        assert noted(error="lost") == []

    def test_a_used_up_allowance_says_that_the_run_is_inconclusive(self) -> None:
        assert noted(allowance_used_up=True) == [
            "Note: recovery used up its allowance; the run is inconclusive"
        ]


class TestUngrouped:
    def test_crashes_that_could_not_be_grouped_are_not_hidden(self) -> None:
        recorded = (
            *group(CrashKind.JAVA, "A", "a.B.c", count=2).occurrences,
            *group(CrashKind.STRICT_MODE, "B", "a.B.d").occurrences,
        )
        lines = findings(ctx=replace(context(), occurrences=recorded))
        assert lines == [
            "Findings:   3 crashes recorded but not grouped (2 failures, 1 low); see the log"
        ]

    def test_one_crash_is_singular(self) -> None:
        recorded = group(CrashKind.ANR, "A").occurrences
        assert findings(ctx=replace(context(), occurrences=recorded)) == [
            "Findings:   1 crash recorded but not grouped (1 failure, 0 low); see the log"
        ]


class TestSeed:
    def test_the_seed_is_the_last_line(self) -> None:
        assert summary()[-1] == "Seed:       1234567890"

    def test_it_stays_last_after_the_notes(self) -> None:
        lines = summary(reason=EndReason.CRASH_LOOP, gaps=[gap(0, 1)])
        assert lines[-1] == "Seed:       1234567890"
        assert lines[-2].startswith("Capture gaps")


_TEXT = st.text(st.characters(exclude_categories=["Cs"]), min_size=1, max_size=12)
_PACKAGES = st.sampled_from([TARGET, "com.other.app", "org.example.lib"])


@st.composite
def _groups(draw: st.DrawFn) -> CrashGroup:
    kind = draw(st.sampled_from(CrashKind))
    frames = tuple(draw(st.lists(_TEXT, max_size=3)))
    return group(
        kind,
        draw(_TEXT),
        *frames,
        seconds=draw(st.integers(0, 600)),
        count=draw(st.integers(1, 4)),
        package=draw(_PACKAGES),
        # A Java crash read from the log stream has a stack, so a minimal one is a record.
        source=CrashSource.LOG_STREAM if frames or kind is CrashKind.JAVA else None,
        message=draw(st.none() | _TEXT),
        raw_report=draw(_TEXT),
    )


_GAPS = st.builds(
    gap,
    start=st.integers(0, 100),
    end=st.integers(100, 4000),
    reconciled=st.integers(0, 9),
)
_FINDING_LINE = re.compile(r"  \d+\. ")
_COUNT = st.integers(0, 2000)
_OUTCOMES = st.fixed_dictionaries(
    {
        "executed_commands": _COUNT,
        "allowance_used_up": st.booleans(),
        "coverage": st.lists(
            st.builds(VectorCoverage, _TEXT, _COUNT, st.none() | _COUNT, st.booleans()), max_size=2
        ).map(tuple),
        "unavailable_vectors": st.lists(st.sampled_from(ChaosVector), max_size=3).map(tuple),
        "disabled_vectors": st.lists(_TEXT, max_size=2).map(tuple),
        "error": st.none() | _TEXT,
        "refused_intents": _COUNT,
        "refused_service_intents": _COUNT,
    }
)


@given(
    st.lists(_groups(), max_size=6),
    st.lists(_GAPS, max_size=3),
    st.sampled_from(EndReason),
    _OUTCOMES,
    st.randoms(use_true_random=False),
)
def test_the_summary_has_one_line_for_each_finding_and_ends_with_the_seed(
    found: list[CrashGroup],
    gaps: list[CrashStreamGap],
    reason: EndReason,
    changes: dict[str, object],
    shuffler: Random,
) -> None:
    given = replace(outcome_of(ended(reason)), **changes)  # pyright: ignore[reportArgumentType]
    lines = summary(reason=reason, groups=found, gaps=gaps, outcome=given)
    assert sum(_FINDING_LINE.match(line) is not None for line in lines) == len(found)
    assert all(line.isprintable() for line in lines)
    assert lines[-1] == "Seed:       1234567890"
    assert summary(reason=reason, groups=found, gaps=gaps, outcome=given) == lines
    shuffled = list(found)
    shuffler.shuffle(shuffled)
    assert summary(reason=reason, groups=shuffled, gaps=gaps, outcome=given) == lines
