# SPDX-License-Identifier: Apache-2.0
"""Makes the `CrashEvent` of a detection, with every text that leaves the adapter masked."""

import itertools
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime

from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource
from bombarda.domain.identity import PackageName
from bombarda.domain.secret import Placeholder, Secret, mask_secrets
from bombarda.domain.stack_trace import StackFrame, StackTrace
from bombarda.infrastructure.platforms.android.crash_merger import Detection

_IDS = itertools.count(1)


def next_id() -> str:
    """An id that no other event of this run has."""
    return f"crash-{next(_IDS)}"


def detected_event(
    package: PackageName,
    detection: Detection,
    secrets: Mapping[Placeholder, Secret],
    stack: StackTrace | None = None,
) -> CrashEvent:
    """The event of a crash: the report's stack, text and PID when there is a report.

    A crash known from its record alone has no stack, unless `stack` was found elsewhere
    (the dropbox entry of an ANR).
    """
    report, record = detection.report, detection.record
    if report is not None:
        error_type, source, raw = report.error_type, CrashSource.LOG_STREAM, report.raw
        stack = report.stack or stack
    else:
        assert record is not None
        error_type, source = record.error_type, CrashSource.SYSTEM_EVENT
        raw = f"{record.error_type}: {record.detail}" if record.detail else record.error_type
    return masked(
        CrashEvent(
            id=next_id(),
            kind=detection.kind,
            package=package,
            process=detection.process,
            pid=detection.pid,
            occurred_at=detection.time,
            error_type=error_type,
            source=source,
            stack=stack,
            raw_report=raw,
        ),
        secrets,
    )


def system_event(
    package: PackageName,
    kind: CrashKind,
    process: str,
    pid: int | None,
    time: datetime,
    error_type: str,
    raw: str,
    secrets: Mapping[Placeholder, Secret],
) -> CrashEvent:
    """The event of a crash that only the system registered, such as one found in `exit-info`."""
    return masked(
        CrashEvent(
            id=next_id(),
            kind=kind,
            package=package,
            process=process,
            pid=pid,
            occurred_at=time,
            error_type=error_type,
            source=CrashSource.SYSTEM_EVENT,
            stack=None,
            raw_report=raw,
        ),
        secrets,
    )


def masked(event: CrashEvent, secrets: Mapping[Placeholder, Secret]) -> CrashEvent:
    """The event with no secret in any of its texts."""
    if not secrets:
        return event
    return replace(
        event,
        process=mask_secrets(event.process, secrets),
        error_type=mask_secrets(event.error_type, secrets),
        stack=_mask_trace(event.stack, secrets),
        raw_report=mask_secrets(event.raw_report, secrets),
    )


def _mask_trace(
    trace: StackTrace | None, secrets: Mapping[Placeholder, Secret]
) -> StackTrace | None:
    if trace is None:
        return None
    return StackTrace(
        mask_secrets(trace.error_type, secrets),
        None if trace.message is None else mask_secrets(trace.message, secrets),
        tuple(_mask_frame(frame, secrets) for frame in trace.frames),
        _mask_trace(trace.cause, secrets),
    )


def _mask_frame(frame: StackFrame, secrets: Mapping[Placeholder, Secret]) -> StackFrame:
    return StackFrame(
        mask_secrets(frame.owner, secrets),
        None if frame.symbol is None else mask_secrets(frame.symbol, secrets),
        None if frame.file is None else mask_secrets(frame.file, secrets),
        frame.line,
        frame.offset,
    )
