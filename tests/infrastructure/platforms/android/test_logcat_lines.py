# SPDX-License-Identifier: Apache-2.0
"""The reading of one logcat line, in the three forms that the adapter can meet."""

from datetime import UTC, datetime, timedelta

import pytest

from bombarda.infrastructure.platforms.android.logcat_lines import (
    LogLine,
    TimeReference,
    parse_log_line,
)

REFERENCE = TimeReference(2026, timedelta(hours=1))


def test_reads_the_epoch_form_that_the_adapter_asks_for() -> None:
    line = parse_log_line("         1797704311.106   270   271 I auditd  : type=2000 audit(0.0:1)")

    assert line == LogLine(
        datetime(2026, 12, 19, 18, 18, 31, 106000, tzinfo=UTC),
        270,
        271,
        "I",
        "auditd",
        "type=2000 audit(0.0:1)",
    )


def test_reads_the_year_and_zone_form_into_utc() -> None:
    line = parse_log_line("2026-12-19 18:18:50.397 +0100   770  2064 W Tag: warning")

    assert line is not None
    assert line.time == datetime(2026, 12, 19, 17, 18, 50, 397000, tzinfo=UTC)
    assert (line.pid, line.tid, line.level, line.message) == (770, 2064, "W", "warning")


def test_reads_a_negative_zone() -> None:
    line = parse_log_line("2026-12-19 18:18:50.397 -0530   770  2064 W Tag: x")

    assert line is not None
    assert line.time == datetime(2026, 12, 19, 23, 48, 50, 397000, tzinfo=UTC)


def test_reads_the_default_form_with_the_year_and_zone_of_the_caller() -> None:
    line = parse_log_line(
        "12-19 12:45:33.781  9503  9503 E AndroidRuntime: FATAL EXCEPTION: main", REFERENCE
    )

    assert line is not None
    assert line.time == datetime(2026, 12, 19, 11, 45, 33, 781000, tzinfo=UTC)
    assert (line.tag, line.message) == ("AndroidRuntime", "FATAL EXCEPTION: main")


def test_the_default_form_needs_a_reference() -> None:
    assert parse_log_line("12-19 12:45:33.781  9503  9503 E Tag: x") is None


def test_a_date_that_does_not_exist_is_not_a_line() -> None:
    assert parse_log_line("02-30 12:45:33.781  9503  9503 E Tag: x", REFERENCE) is None


@pytest.mark.parametrize(
    "text", ["", "--------- beginning of crash", "garbage", "12-19 12:45 not a line"]
)
def test_what_is_not_an_entry_is_not_a_line(text: str) -> None:
    assert parse_log_line(text, REFERENCE) is None


def test_a_message_keeps_its_leading_tab_and_its_colons() -> None:
    line = parse_log_line(
        "12-19 12:45:33.781  9503  9503 E Dummy   : \tat a.B.c(B.java:1): x", REFERENCE
    )

    assert line is not None
    assert (line.tag, line.message) == ("Dummy", "\tat a.B.c(B.java:1): x")


def test_a_message_can_be_empty() -> None:
    line = parse_log_line("12-19 12:45:33.781  9503  9503 I Tag    : ", REFERENCE)

    assert line is not None
    assert (line.tag, line.message) == ("Tag", "")
