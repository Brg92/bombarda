# SPDX-License-Identifier: Apache-2.0
"""Golden logcat samples, read the way the sentinel reads a stream."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bombarda.infrastructure.platforms.android.crash_reports import LogReport, LogScanner
from bombarda.infrastructure.platforms.android.logcat_lines import (
    LogLine,
    TimeReference,
    parse_log_line,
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
