# SPDX-License-Identifier: Apache-2.0
"""A crash whose two signals both arrive is counted once, however slow they are (ADR-0064)."""

import math
from dataclasses import dataclass
from datetime import timedelta

from hypothesis import given, settings
from hypothesis import strategies as st

from bombarda.domain.crash import CrashKind
from bombarda.infrastructure.platforms.android.crash_merger import (
    JAVA_WINDOW,
    SLOW_WINDOW,
    CrashMerger,
    Detection,
)
from bombarda.infrastructure.platforms.android.crash_reports import LogReport
from bombarda.infrastructure.platforms.android.system_records import SystemRecord
from tests.infrastructure.platforms.android.logcat_samples import EPOCH

APP = "com.example.app"
MAX_DELAY_MS = 8_000  # well under the 30 s for which a returned crash is remembered


@dataclass(frozen=True)
class Signal:
    """A report or a record, and the second of the host clock at which it arrives."""

    arrival: float
    item: LogReport | SystemRecord


@st.composite
def histories(draw: st.DrawFn) -> tuple[int, list[Signal]]:
    """Crashes of one process, and their signals in the order in which they arrive.

    The times of each source increase, and so do its arrivals. The two sources are otherwise
    independent: a signal may arrive long after the grace of its counterpart ran out.
    """
    kind = draw(st.sampled_from([CrashKind.JAVA, CrashKind.NATIVE, CrashKind.ANR]))
    window = JAVA_WINDOW if kind is CrashKind.JAVA else SLOW_WINDOW
    window_ms = window // timedelta(milliseconds=1)
    # One PID for all is the case in which it cannot tell the crashes apart.
    shared_pid = draw(st.booleans())
    count = draw(st.integers(1, 8))

    reports: list[Signal] = []
    records: list[Signal] = []
    report_ms = record_ms = 10_000
    report_arrival = record_arrival = 0
    for index in range(count):
        report_ms += draw(st.integers(2, 4_000))
        record_ms = max(record_ms + 1, report_ms + draw(st.integers(-window_ms, window_ms)))
        report_arrival = max(report_arrival, report_ms + draw(st.integers(0, MAX_DELAY_MS)))
        record_arrival = max(record_arrival, record_ms + draw(st.integers(0, MAX_DELAY_MS)))
        pid = 100 if shared_pid else 100 + index
        reports.append(
            Signal(
                report_arrival / 1000,
                LogReport(
                    kind,
                    EPOCH + timedelta(milliseconds=report_ms),
                    APP,
                    pid,
                    "Error",
                    None,
                    "raw",
                ),
            )
        )
        records.append(
            Signal(
                record_arrival / 1000,
                SystemRecord(
                    kind,
                    EPOCH + timedelta(milliseconds=record_ms),
                    APP,
                    None if kind is CrashKind.NATIVE else pid,
                    "Error",
                    "detail",
                ),
            )
        )

    signals: list[Signal] = []
    while reports or records:
        if not records or (reports and reports[0].arrival < records[0].arrival):
            source = reports
        elif not reports or records[0].arrival < reports[0].arrival:
            source = records
        else:
            source = draw(st.sampled_from([reports, records]))
        signals.append(source.pop(0))
    return count, signals


@settings(max_examples=2_000)
@given(histories())
def test_as_many_crashes_come_out_as_went_in(history: tuple[int, list[Signal]]) -> None:
    count, signals = history
    merger = CrashMerger(lambda process: process == APP)
    found: list[Detection] = []

    for signal in signals:
        found += merger.poll(signal.arrival)
        if isinstance(signal.item, LogReport):
            found += merger.add_report(signal.item, signal.arrival)
        else:
            found += merger.add_record(signal.item, signal.arrival)
    found += merger.poll(math.inf)

    assert len(found) == count
