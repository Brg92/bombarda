# SPDX-License-Identifier: Apache-2.0
"""CrashKind, Severity and CrashEvent."""

from datetime import UTC, datetime, timedelta, timezone

import pytest

from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource, Severity
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.stack_trace import StackTrace

NOW = datetime(2026, 1, 1, tzinfo=UTC)
STACK = StackTrace("java.lang.NullPointerException", None, ())


def make_event(
    *,
    event_id: str = "crash-1",
    kind: CrashKind = CrashKind.JAVA,
    pid: int | None = 1234,
    occurred_at: datetime = NOW,
    error_type: str = "java.lang.NullPointerException",
    source: CrashSource = CrashSource.LOG_STREAM,
    stack: StackTrace | None = STACK,
) -> CrashEvent:
    return CrashEvent(
        id=event_id,
        kind=kind,
        package=PackageName("com.example.app"),
        process="com.example.app:remote",
        pid=pid,
        occurred_at=occurred_at,
        error_type=error_type,
        source=source,
        stack=stack,
        raw_report="",
    )


@pytest.mark.parametrize(
    ("kind", "is_failure"),
    [
        (CrashKind.JAVA, True),
        (CrashKind.NATIVE, True),
        (CrashKind.ANR, True),
        (CrashKind.NON_FATAL, False),
        (CrashKind.STRICT_MODE, False),
    ],
)
def test_only_crashes_and_anrs_are_failures(kind: CrashKind, is_failure: bool) -> None:
    assert kind.is_failure is is_failure


def test_severity_is_ordered() -> None:
    assert sorted(Severity) == [Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL]
    assert max(Severity.HIGH, Severity.LOW, Severity.MEDIUM) is Severity.HIGH


def test_a_crash_has_an_id() -> None:
    assert make_event(event_id="1").id == "1"
    with pytest.raises(InvariantViolation):
        make_event(event_id="")


def test_a_crash_has_an_error_type() -> None:
    assert make_event(error_type="SIGSEGV").error_type == "SIGSEGV"
    with pytest.raises(InvariantViolation):
        make_event(error_type="")


@pytest.mark.parametrize("pid", [None, 1])
def test_a_pid_is_positive_or_unknown(pid: int | None) -> None:
    assert make_event(pid=pid).pid == pid


def test_a_pid_is_not_zero() -> None:
    with pytest.raises(InvariantViolation):
        make_event(pid=0)


@pytest.mark.parametrize(
    "occurred_at",
    [datetime(2026, 1, 1), datetime(2026, 1, 1, tzinfo=timezone(timedelta(hours=1)))],
    ids=["naive", "not UTC"],
)
def test_the_time_of_a_crash_is_in_utc(occurred_at: datetime) -> None:
    with pytest.raises(InvariantViolation):
        make_event(occurred_at=occurred_at)


@pytest.mark.parametrize("source", CrashSource)
@pytest.mark.parametrize("kind", CrashKind)
def test_only_a_java_crash_read_from_the_log_stream_needs_a_stack(
    kind: CrashKind, source: CrashSource
) -> None:
    if (kind, source) == (CrashKind.JAVA, CrashSource.LOG_STREAM):
        with pytest.raises(InvariantViolation):
            make_event(kind=kind, source=source, stack=None)
    else:
        assert make_event(kind=kind, source=source, stack=None).stack is None
