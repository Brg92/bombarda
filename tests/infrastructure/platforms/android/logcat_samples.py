# SPDX-License-Identifier: Apache-2.0
"""Golden logcat samples, read the way the sentinel reads a stream."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bombarda.infrastructure.platforms.android.crash_merger import CrashMerger, Detection
from bombarda.infrastructure.platforms.android.crash_reports import LogReport, LogScanner
from bombarda.infrastructure.platforms.android.logcat_lines import (
    LogLine,
    TimeReference,
    parse_log_line,
)
from bombarda.infrastructure.platforms.android.system_records import (
    parse_process_start,
    parse_system_record,
)

GOLDEN = Path(__file__).resolve().parents[3] / "golden" / "android" / "logcat"
# The samples were recorded on emulators set to UTC+1; the year-less lines need both.
REFERENCE = TimeReference(2026, timedelta(hours=1))
EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


def sample_lines(relative: str) -> Iterator[LogLine]:
    with (GOLDEN / relative).open(encoding="utf-8", errors="replace") as stream:
        for text in stream:
            if line := parse_log_line(text.rstrip("\n"), REFERENCE):
                yield line


def scan_sample(relative: str) -> list[LogReport]:
    """Every report of a sample, with time moving as the device clock does."""
    scanner = LogScanner()
    reports: list[LogReport] = []
    for line in sample_lines(relative):
        reports += scanner.feed(line, line.time.timestamp())
    return reports + scanner.flush()


def replay(
    stream: str | None, events: str | None, package: str, *, grace: float = 2.0
) -> list[Detection]:
    """What the merger returns for a stream sample and an events sample played together.

    The two files are interleaved by device time, as two live streams would be, and the clock
    of the scanner and the merger is the device time, so that no real time passes.
    """
    merger = CrashMerger(
        lambda process: process == package or process.startswith(f"{package}:"), grace
    )
    scanner = LogScanner(wants_pid=merger.wants_pid)
    entries: list[tuple[datetime, int, LogLine]] = []
    for order, relative in enumerate((events, stream)):
        if relative is not None:
            entries += [(line.time, order, line) for line in sample_lines(relative)]
    found: list[Detection] = []
    now = 0.0
    for _, order, line in sorted(entries, key=lambda entry: entry[:2]):
        now = line.time.timestamp()
        if order == 1:
            for report in scanner.feed(line, now):
                found += merger.add_report(report, now)
        elif record := parse_system_record(line):
            found += merger.add_record(record, now)
        elif start := parse_process_start(line):
            found += merger.add_process(start.pid, start.process, now)
        found += merger.poll(now)
    now += 60.0
    for report in scanner.close_quiet(now):
        found += merger.add_report(report, now)
    return found + merger.poll(now + 60.0)
