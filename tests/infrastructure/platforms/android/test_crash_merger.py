# SPDX-License-Identifier: Apache-2.0
"""The merge of a log report and a system record, the grace, the absorption and the attribution."""

from collections import Counter
from datetime import datetime, timedelta

import pytest

from bombarda.domain.crash import CrashKind
from bombarda.infrastructure.platforms.android import crash_merger
from bombarda.infrastructure.platforms.android.crash_merger import CrashMerger, Detection
from bombarda.infrastructure.platforms.android.crash_reports import LogReport
from bombarda.infrastructure.platforms.android.system_records import SystemRecord
from tests.infrastructure.platforms.android.logcat_samples import EPOCH, replay

APP = "com.example.app"
NPE = "java.lang.NullPointerException"


def at(seconds: float) -> datetime:
    return EPOCH + timedelta(seconds=seconds)


def report(
    seconds: float = 10.0,
    *,
    kind: CrashKind = CrashKind.JAVA,
    process: str | None = APP,
    pid: int | None = 100,
    error_type: str = NPE,
) -> LogReport:
    return LogReport(kind, at(seconds), process, pid, error_type, None, "raw")


def record(
    seconds: float = 10.0,
    *,
    kind: CrashKind = CrashKind.JAVA,
    process: str = APP,
    pid: int | None = 100,
    error_type: str = NPE,
) -> SystemRecord:
    return SystemRecord(kind, at(seconds), process, pid, error_type, "detail")


def merger() -> CrashMerger:
    return CrashMerger(lambda process: process == APP or process.startswith(f"{APP}:"))


def sides(found: list[Detection]) -> list[tuple[bool, bool]]:
    return [(d.report is not None, d.record is not None) for d in found]


# --- matching -----------------------------------------------------------------------------


@pytest.mark.parametrize("report_first", [True, False])
def test_a_report_and_a_record_of_one_crash_make_one_detection_whatever_comes_first(
    report_first: bool,
) -> None:
    m = merger()

    if report_first:
        first = m.add_report(report(), 0.0)
        second = m.add_record(record(10.003), 0.1)
    else:
        first = m.add_record(record(10.003), 0.0)
        second = m.add_report(report(), 0.1)

    assert first == []
    assert sides(second) == [(True, True)]
    assert (second[0].process, second[0].pid, second[0].kind) == (APP, 100, CrashKind.JAVA)
    assert m.poll(60.0) == []


@pytest.mark.parametrize(
    ("kind", "window"),
    [(CrashKind.JAVA, 1.0), (CrashKind.NATIVE, 3.0), (CrashKind.ANR, 3.0)],
)
def test_the_window_between_the_two_depends_on_the_kind_and_counts_both_ways(
    kind: CrashKind, window: float
) -> None:
    inside = merger()
    inside.add_record(record(10.0 - window, kind=kind), 0.0)
    outside = merger()
    outside.add_record(record(9.99 - window, kind=kind), 0.0)

    assert sides(inside.add_report(report(10.0, kind=kind), 0.1)) == [(True, True)]
    assert outside.add_report(report(10.0, kind=kind), 0.1) == []
    assert sorted(sides(outside.poll(5.0))) == [(False, True), (True, False)]


def slow_report(seconds: float, kind: CrashKind, pid: int = 100) -> LogReport:
    return report(seconds, kind=kind, pid=pid, error_type="SIGSEGV")


def slow_record(seconds: float, kind: CrashKind, pid: int = 100) -> SystemRecord:
    """The record of a native crash carries no PID of the application."""
    known = None if kind is CrashKind.NATIVE else pid
    return record(seconds, kind=kind, pid=known, error_type="SIGSEGV")


@pytest.mark.parametrize("kind", [CrashKind.NATIVE, CrashKind.ANR])
@pytest.mark.parametrize("gap", [0.95, 1.5, 2.9])
@pytest.mark.parametrize("report_first", [True, False])
@pytest.mark.parametrize("late", [False, True])
def test_the_slow_signals_of_one_crash_are_counted_once(
    kind: CrashKind, gap: float, report_first: bool, late: bool
) -> None:
    m = merger()
    first_at, second_at = 10.0, 10.0 + gap
    arrival = 4.0 if late else 0.5

    if report_first:
        found = m.add_report(slow_report(first_at, kind), 0.0) + m.poll(arrival)
        found += m.add_record(slow_record(second_at, kind), arrival)
    else:
        found = m.add_record(slow_record(first_at, kind), 0.0) + m.poll(arrival)
        found += m.add_report(slow_report(second_at, kind), arrival)
    found += m.poll(60.0)

    assert len(found) == 1
    # Within the grace the two are merged; after it the first was already returned alone.
    assert sides(found) == [(report_first or not late, not report_first or not late)]


@pytest.mark.parametrize("kind", [CrashKind.NATIVE, CrashKind.ANR])
def test_two_slow_crashes_two_seconds_apart_with_all_their_signals_stay_two(
    kind: CrashKind,
) -> None:
    m = merger()
    found = m.add_report(slow_report(10.0, kind, pid=1), 0.0)
    found += m.add_report(slow_report(12.0, kind, pid=2), 0.0)
    found += m.add_record(slow_record(11.5, kind, pid=1), 0.1)
    found += m.add_record(slow_record(13.5, kind, pid=2), 0.1)

    assert sides(found) == [(True, True), (True, True)]
    assert [d.pid for d in found] == [1, 2]
    assert m.poll(60.0) == []


@pytest.mark.parametrize("report_first", [True, False])
def test_a_late_signal_goes_to_the_older_crash_returned_alone_before_the_waiting_one(
    report_first: bool,
) -> None:
    m = merger()
    kind = CrashKind.NATIVE
    if report_first:
        first = m.add_report(slow_report(10.0, kind, pid=1), 0.0) + m.poll(2.0)
        first += m.add_report(slow_report(12.0, kind, pid=2), 2.0)
        found = m.add_record(slow_record(12.9, kind), 2.9)
        found += m.add_record(slow_record(14.9, kind), 3.5)
    else:
        first = m.add_record(slow_record(10.0, kind), 0.0) + m.poll(2.0)
        first += m.add_record(slow_record(12.0, kind), 2.0)
        found = m.add_report(slow_report(12.9, kind, pid=1), 2.9)
        found += m.add_report(slow_report(14.9, kind, pid=2), 3.5)

    assert len(first + found + m.poll(60.0)) == 2


@pytest.mark.parametrize("report_first", [True, False])
@pytest.mark.parametrize("late", [1, 2])
def test_two_java_crashes_a_second_apart_stay_two_when_their_signals_are_late(
    report_first: bool, late: int
) -> None:
    """INT-04: two processes, so two PIDs; `late` signals of the second source miss the grace."""
    m = merger()
    reports = [report(10.0, pid=1), report(11.0, pid=2)]
    records = [record(10.003, pid=1), record(11.003, pid=2)]
    found: list[Detection] = []

    for i in range(2):
        found += m.add_report(reports[i], 0.0) if report_first else m.add_record(records[i], 0.0)
    for i in range(2):
        now = 5.0 if i >= 2 - late else 0.1
        found += m.poll(now)
        found += m.add_record(records[i], now) if report_first else m.add_report(reports[i], now)
    found += m.poll(60.0)

    assert [d.pid for d in found] == [1, 2]


def test_java_crashes_one_and_a_half_seconds_apart_are_not_merged() -> None:
    m = merger()
    m.add_report(report(10.0), 0.0)

    assert m.add_record(record(11.5), 0.1) == []
    assert len(m.poll(5.0)) == 2


def test_the_matching_is_one_to_one_and_oldest_first() -> None:
    m = merger()
    m.add_record(record(10.0, pid=1), 0.0)
    m.add_record(record(10.5, pid=1), 0.0)

    first = m.add_report(report(10.4, pid=1), 0.1)
    second = m.add_report(report(10.6, pid=1), 0.1)

    assert [d.record.time for d in first + second if d.record] == [at(10.0), at(10.5)]
    assert m.poll(60.0) == []


def test_two_crashes_one_second_apart_in_two_processes_stay_two() -> None:
    m = merger()
    found: list[Detection] = []
    found += m.add_report(report(10.0, pid=1), 0.0)
    found += m.add_report(report(11.0, pid=2, process=f"{APP}:remote"), 0.0)
    found += m.add_record(record(10.0, pid=1), 0.1)
    found += m.add_record(record(11.0, pid=2, process=f"{APP}:remote"), 0.1)

    assert sides(found) == [(True, True), (True, True)]
    assert [d.process for d in found] == [APP, f"{APP}:remote"]


def test_two_crashes_of_one_process_with_two_pids_inside_the_window_stay_two() -> None:
    m = merger()
    found = m.add_report(report(10.0, pid=1), 0.0) + m.add_report(report(10.8, pid=2), 0.0)
    found += m.add_record(record(10.8, pid=2), 0.1) + m.add_record(record(10.0, pid=1), 0.1)

    assert sorted((d.pid, d.report is not None, d.record is not None) for d in found) == [
        (1, True, True),
        (2, True, True),
    ]


def test_a_java_report_and_record_must_name_the_same_error() -> None:
    m = merger()
    m.add_report(report(error_type="java.lang.Error"), 0.0)

    assert m.add_record(record(), 0.1) == []
    assert sorted(sides(m.poll(5.0))) == [(False, True), (True, False)]


def test_a_native_record_has_no_pid_and_matches_by_process_and_time() -> None:
    m = merger()
    m.add_report(report(kind=CrashKind.NATIVE, pid=4242, error_type="SIGSEGV"), 0.0)

    found = m.add_record(record(10.2, kind=CrashKind.NATIVE, pid=None, error_type="SIGSEGV"), 0.1)

    assert sides(found) == [(True, True)]
    assert found[0].pid == 4242


def test_an_anr_whose_record_comes_first_by_most_of_a_second_is_matched() -> None:
    m = merger()
    m.add_record(record(10.0, kind=CrashKind.ANR, pid=7, error_type="Input dispatching"), 0.0)

    found = m.add_report(
        report(10.71, kind=CrashKind.ANR, pid=7, error_type="Input dispatching"), 0.7
    )

    assert sides(found) == [(True, True)]


def test_the_pids_of_a_report_and_a_record_must_agree_when_both_are_real() -> None:
    m = merger()
    m.add_report(report(pid=1), 0.0)

    assert m.add_record(record(pid=2), 0.1) == []


# --- the grace ----------------------------------------------------------------------------


def test_a_lone_report_is_returned_after_the_grace_and_not_before() -> None:
    m = merger()
    m.add_report(report(), 5.0)

    assert m.poll(6.99) == []
    assert m.waiting
    assert sides(m.poll(7.0)) == [(True, False)]
    assert not m.waiting


def test_a_lone_record_is_returned_after_the_grace_and_not_before() -> None:
    m = merger()
    m.add_record(record(), 5.0)

    assert m.poll(6.99) == []
    [found] = m.poll(7.0)
    assert (found.report, found.record is not None, found.pid) == (None, True, 100)


def test_the_returned_detections_are_in_the_order_of_the_device_time() -> None:
    m = merger()
    m.add_record(record(12.0, pid=3), 0.0)
    m.add_report(report(11.0, pid=2), 0.0)
    m.add_record(record(10.0, pid=1), 0.0)

    assert [d.time for d in m.poll(5.0)] == [at(10.0), at(11.0), at(12.0)]


# --- late counterparts and replays --------------------------------------------------------


def test_a_report_that_comes_after_its_record_was_returned_alone_is_dropped() -> None:
    m = merger()
    m.add_record(record(10.0), 0.0)
    assert sides(m.poll(2.0)) == [(False, True)]

    assert m.add_report(report(10.2), 9.0) == []

    assert m.poll(60.0) == []


def test_a_record_that_comes_after_its_report_was_returned_alone_is_dropped() -> None:
    m = merger()
    m.add_report(report(10.0), 0.0)
    assert sides(m.poll(2.0)) == [(True, False)]

    assert m.add_record(record(10.2), 9.0) == []

    assert m.poll(60.0) == []


def test_the_absorption_uses_the_device_times_and_never_the_order_of_arrival() -> None:
    m = merger()
    m.add_record(record(10.0, pid=1), 0.0)
    m.poll(2.0)
    # The report of a later crash arrives first and is not the late report of the earlier one.
    later = m.add_report(report(20.0, pid=2), 3.0)
    late = m.add_report(report(10.1, pid=1), 4.0)

    assert later == []
    assert late == []
    assert sides(m.poll(60.0)) == [(True, False)]


def test_the_absorption_lasts_thirty_seconds_of_device_time() -> None:
    m = merger()
    m.add_record(record(10.0), 0.0)
    m.poll(2.0)
    m.add_record(record(100.0, pid=9), 3.0)  # moves the device clock on by a minute and a half

    assert m.add_report(report(10.1), 4.0) == []
    assert sides(m.poll(60.0)) == [(True, False), (False, True)]


def test_a_replayed_report_or_record_is_not_a_second_crash() -> None:
    m = merger()
    first = m.add_report(report(), 0.0) + m.add_record(record(), 0.1)

    again = m.add_report(report(), 5.0) + m.add_record(record(), 5.1)

    assert sides(first) == [(True, True)]
    assert again == []
    assert m.poll(60.0) == []


# --- attribution --------------------------------------------------------------------------


@pytest.mark.parametrize("process", ["com.other.app", f"{APP}x", f"{APP}.other", "system_server"])
def test_the_crashes_of_other_processes_are_ignored(process: str) -> None:
    m = merger()

    assert m.add_report(report(process=process), 0.0) == []
    assert m.add_record(record(process=process), 0.0) == []
    assert m.poll(60.0) == []
    assert not m.waiting


def test_a_secondary_process_of_the_app_counts() -> None:
    m = merger()
    m.add_report(report(process=f"{APP}:sync"), 0.0)

    found = m.add_record(record(process=f"{APP}:sync"), 0.1)

    assert [d.process for d in found] == [f"{APP}:sync"]


def test_a_logged_exception_of_a_known_pid_is_returned_at_once() -> None:
    m = merger()
    m.add_process(77, APP, 0.0)

    found = m.add_report(report(kind=CrashKind.NON_FATAL, process=None, pid=77), 1.0)

    assert [(d.kind, d.process, d.pid, d.record) for d in found] == [
        (CrashKind.NON_FATAL, APP, 77, None)
    ]


def test_a_logged_exception_of_an_unknown_pid_waits_for_its_process_start() -> None:
    m = merger()
    held = m.add_report(report(kind=CrashKind.STRICT_MODE, process=None, pid=77), 1.0)

    found = m.add_process(77, f"{APP}:remote", 1.5)

    assert held == []
    assert [(d.kind, d.process) for d in found] == [(CrashKind.STRICT_MODE, f"{APP}:remote")]
    assert m.poll(60.0) == []


def test_a_logged_exception_of_an_unknown_pid_is_dropped_after_the_grace() -> None:
    m = merger()
    m.add_report(report(kind=CrashKind.NON_FATAL, process=None, pid=77), 1.0)

    assert m.poll(2.9) == []
    assert m.waiting
    assert m.poll(3.0) == []
    assert not m.waiting
    assert m.add_process(77, APP, 3.1) == []


def test_a_logged_exception_of_another_app_is_dropped_at_once() -> None:
    m = merger()
    m.add_process(5, "com.other.app", 0.0)

    assert m.add_report(report(kind=CrashKind.NON_FATAL, process=None, pid=5), 1.0) == []
    assert not m.waiting


def test_a_pid_may_be_the_apps_unless_it_is_known_to_be_another() -> None:
    m = merger()
    m.add_process(5, "com.other.app", 0.0)
    m.add_process(6, f"{APP}:x", 0.0)

    assert (m.wants_pid(5), m.wants_pid(6), m.wants_pid(7)) == (False, True, True)


def test_a_crash_report_teaches_the_pid_of_its_process() -> None:
    m = merger()
    m.add_report(report(pid=12), 0.0)

    found = m.add_report(report(2.0, kind=CrashKind.NON_FATAL, process=None, pid=12), 0.5)

    assert [d.process for d in found] == [APP]


def test_a_pid_that_is_reused_is_known_by_its_last_process() -> None:
    m = merger()
    m.add_process(5, APP, 0.0)
    m.add_process(5, "com.other.app", 1.0)

    assert not m.wants_pid(5)


def test_the_table_of_processes_is_bounded(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(crash_merger, "MAX_PROCESSES", 3)
    m = merger()
    for pid in range(1, 6):
        m.add_process(pid, "com.other.app", 0.0)

    assert [m.wants_pid(pid) for pid in range(1, 6)] == [True, True, False, False, False]


def test_a_flush_returns_what_is_held_that_belongs_to_the_target() -> None:
    m = merger()
    m.add_process(8, APP, 0.0)
    m.add_report(report(10.0), 0.0)
    m.add_record(record(20.0, pid=9), 0.0)
    m.add_report(report(30.0, kind=CrashKind.NON_FATAL, process=None, pid=8), 0.0)
    m.add_report(report(31.0, kind=CrashKind.NON_FATAL, process=None, pid=99), 0.0)
    m.add_process(99, "com.other.app", 0.0)

    assert [d.time for d in m.flush()] == [at(10.0), at(20.0)]
    assert not m.waiting
    assert m.flush() == []


def test_the_recent_detections_are_kept_for_the_reconciliation() -> None:
    m = merger()
    m.add_report(report(10.0, pid=1), 0.0)
    m.add_record(record(10.0, pid=1), 0.0)

    assert m.recent_detections() == [(APP, 1, at(10.0))]


# --- golden samples -----------------------------------------------------------------------


@pytest.mark.parametrize("android", ["android16", "android10"])
@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("java", [("non_fatal", True, False), ("strict_mode", True, False), ("java", True, True)]),
        ("native", [("native", True, True)]),
        ("anr", [("anr", True, True)]),
        ("flood", [("java", False, True)]),
        ("low", [("non_fatal", True, False), ("strict_mode", True, False)]),
        (
            "other-app",
            [("non_fatal", True, False), ("strict_mode", True, False), ("java", True, True)],
        ),
    ],
)
def test_the_dummy_scenarios_make_the_detections_of_the_catalog(
    android: str, name: str, expected: list[tuple[str, bool, bool]]
) -> None:
    found = replay(
        f"{android}/dummy-{name}-stream.log",
        f"{android}/dummy-{name}-events.log",
        "dev.bombarda.dummy",
    )

    assert [(d.kind.value, d.report is not None, d.record is not None) for d in found] == expected


@pytest.mark.parametrize("android", ["android16", "android10"])
@pytest.mark.parametrize("name", ["java", "native", "anr", "flood", "low", "other-app"])
def test_nothing_of_the_dummy_app_is_attributed_to_the_other_app(android: str, name: str) -> None:
    found = replay(
        f"{android}/dummy-{name}-stream.log",
        f"{android}/dummy-{name}-events.log",
        "dev.bombarda.testapp",
    )

    assert found == []


@pytest.mark.parametrize("android", ["android16", "android10"])
def test_the_runs_of_fifty_java_ten_native_and_five_anr_are_all_merged_once(android: str) -> None:
    found = replay(
        f"{android}/logcat-stream-50java-10native-5anr.log",
        f"{android}/logcat-events-50java-10native-5anr.log",
        "dev.bombarda.crashlab",
    )

    assert Counter((d.kind.value, d.report is not None, d.record is not None) for d in found) == {
        ("java", True, True): 50,
        ("native", True, True): 10,
        ("anr", True, True): 5,
    }


def test_an_unfiltered_run_whose_two_files_do_not_cover_one_window_is_counted_right() -> None:
    found = replay(
        "android16/logcat-unfiltered-stream-4java-2native-1anr.log",
        "android16/logcat-unfiltered-events-8crash-2anr.log",
        "dev.bombarda.crashlab",
    )

    assert Counter((d.kind.value, d.report is not None, d.record is not None) for d in found) == {
        ("java", True, True): 4,
        ("java", False, True): 2,
        ("native", True, True): 2,
        ("anr", True, True): 1,
        ("anr", False, True): 1,
    }
    assert len(found) == 10  # 8 crashes and 2 ANRs of the system's own count


def test_the_other_unfiltered_run_is_merged_whole() -> None:
    found = replay(
        "android10/logcat-unfiltered-stream-2java-10native-1anr.log",
        "android10/logcat-unfiltered-events-12crash-1anr.log",
        "dev.bombarda.crashlab",
    )

    assert Counter((d.kind.value, d.report is not None, d.record is not None) for d in found) == {
        ("java", True, True): 2,
        ("native", True, True): 10,
        ("anr", True, True): 1,
    }
