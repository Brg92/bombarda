# SPDX-License-Identifier: Apache-2.0
"""CaptureGap."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from bombarda.domain.crash import CaptureGap
from bombarda.domain.errors import InvariantViolation

START = datetime(2026, 1, 1, tzinfo=UTC)


def test_a_gap_keeps_its_interval_and_its_count() -> None:
    gap = CaptureGap(START, START + timedelta(seconds=3), 2)

    assert (gap.start, gap.end, gap.reconciled) == (START, START + timedelta(seconds=3), 2)


def test_a_gap_can_be_empty_and_recover_nothing() -> None:
    assert CaptureGap(START, START, 0).reconciled == 0


@pytest.mark.parametrize(
    "bad", [datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=1)))]
)
def test_a_gap_time_is_aware_and_in_utc(bad: datetime) -> None:
    with pytest.raises(InvariantViolation):
        CaptureGap(bad, START, 0)
    with pytest.raises(InvariantViolation):
        CaptureGap(START, bad, 0)


def test_a_gap_cannot_end_before_it_starts() -> None:
    with pytest.raises(InvariantViolation):
        CaptureGap(START, START - timedelta(seconds=1), 0)


def test_a_gap_cannot_recover_a_negative_number_of_crashes() -> None:
    with pytest.raises(InvariantViolation):
        CaptureGap(START, START, -1)
