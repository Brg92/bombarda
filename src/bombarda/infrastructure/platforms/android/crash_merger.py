# SPDX-License-Identifier: Apache-2.0
"""Merges the log report and the system record of a crash into one detection.

The rules are those of ADR-0050 a-c, with the window and the order of ADR-0064.

Pure and synchronous: the caller says what time it is on its monotonic clock, and the times
of the crashes are those of the device. A fatal crash is known from two sources, the report
in the log (the evidence) and the record of the system (the count), and each is matched to at
most one of the other: the oldest it can be of, whether that one is still waiting or was
already returned alone. A signal that waits for its counterpart longer than the grace is
returned alone.
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final, Generic, TypeVar

from bombarda.domain.crash import CrashKind
from bombarda.infrastructure.platforms.android.crash_reports import LogReport
from bombarda.infrastructure.platforms.android.system_records import SystemRecord

GRACE_SECONDS: Final = 2.0  # how long a lone signal waits for the other one (state machine §5.3)
# How far apart the device times of the two signals of one crash may be. A Java application
# can crash twice a second apart; a native crash and an ANR are reported more slowly.
JAVA_WINDOW: Final = timedelta(seconds=1)
SLOW_WINDOW: Final = timedelta(seconds=3)  # native crashes and ANRs
ABSORB: Final = timedelta(seconds=30)  # a late counterpart of a crash this recent is dropped
REMEMBER: Final = timedelta(seconds=60)  # what a restart of a stream can replay
MAX_PROCESSES: Final = 4096
MAX_HELD: Final = 256

_FATAL = (CrashKind.JAVA, CrashKind.NATIVE, CrashKind.ANR)
_T = TypeVar("_T")


@dataclass(frozen=True)
class Detection:
    """One crash, with the report and the record that were found for it, or one of them."""

    kind: CrashKind
    time: datetime
    process: str
    pid: int | None
    report: LogReport | None
    record: SystemRecord | None

    @property
    def error_type(self) -> str:
        source = self.report or self.record
        assert source is not None
        return source.error_type


@dataclass
class _Recent:
    kind: CrashKind
    process: str
    pid: int | None
    error_type: str
    time: datetime
    has_report: bool
    has_record: bool


@dataclass(frozen=True)
class _Waiting(Generic[_T]):
    item: _T
    arrived: float


def _compatible(
    kind: CrashKind,
    process: str,
    pid: int | None,
    error_type: str,
    time: datetime,
    *,
    other_kind: CrashKind,
    other_process: str,
    other_pid: int | None,
    other_error_type: str,
    other_time: datetime,
) -> bool:
    """Whether a report and a record can be of the same crash."""
    return (
        kind is other_kind
        and process == other_process
        and abs(time - other_time) <= (JAVA_WINDOW if kind is CrashKind.JAVA else SLOW_WINDOW)
        and (pid is None or other_pid is None or pid == other_pid)
        and (kind is not CrashKind.JAVA or error_type == other_error_type)
    )


def _lacks(recent: _Recent, report: LogReport | None, record: SystemRecord | None) -> bool:
    """Whether the returned crash lacks this report or record and can be the one it is of."""
    signal = report or record
    assert signal is not None
    assert signal.process is not None
    taken = recent.has_report if report is not None else recent.has_record
    return not taken and _compatible(
        signal.kind,
        signal.process,
        signal.pid,
        signal.error_type,
        signal.time,
        other_kind=recent.kind,
        other_process=recent.process,
        other_pid=recent.pid,
        other_error_type=recent.error_type,
        other_time=recent.time,
    )


def same_crash(report: LogReport, record: SystemRecord) -> bool:
    """Whether the report and the record describe the same crash."""
    return report.process is not None and _compatible(
        report.kind,
        report.process,
        report.pid,
        report.error_type,
        report.time,
        other_kind=record.kind,
        other_process=record.process,
        other_pid=record.pid,
        other_error_type=record.error_type,
        other_time=record.time,
    )


class CrashMerger:
    """Keeps what has been seen and says when it is a crash that belongs to the target."""

    def __init__(self, owned: Callable[[str], bool], grace: float = GRACE_SECONDS) -> None:
        self._owned = owned
        self._grace = grace
        self._reports: list[_Waiting[LogReport]] = []
        self._records: list[_Waiting[SystemRecord]] = []
        self._unattributed: list[_Waiting[LogReport]] = []
        self._processes: dict[int, str] = {}
        self._recent: deque[_Recent] = deque()
        self._history: deque[tuple[str, int | None, datetime]] = deque(maxlen=2048)
        self._seen: dict[tuple[object, ...], datetime] = {}
        self._latest: datetime | None = None

    @property
    def waiting(self) -> bool:
        """Whether something is still held, so that a later call to `poll` may return it."""
        return bool(self._reports or self._records or self._unattributed)

    def wants_pid(self, pid: int) -> bool:
        """Whether a log line of this PID can belong to the target, as far as is known."""
        process = self._processes.get(pid)
        return process is None or self._owned(process)

    def add_process(self, pid: int, process: str, now: float) -> list[Detection]:
        """Learn that a process runs under this PID, and settle what was waiting for it."""
        self._processes.pop(pid, None)
        self._processes[pid] = process
        while len(self._processes) > MAX_PROCESSES:
            del self._processes[next(iter(self._processes))]
        resolved = [held for held in self._unattributed if held.item.pid == pid]
        self._unattributed = [held for held in self._unattributed if held.item.pid != pid]
        return [d for held in resolved if (d := self._attributed(held.item)) is not None]

    def add_report(self, report: LogReport, now: float) -> list[Detection]:
        """Take a report of the log, and return the crashes that this settles."""
        self._advance(report.time)
        key = ("report", report.kind, report.process, report.pid, report.time, report.error_type)
        if not self._first_time(key, report.time):
            return []
        if report.kind not in _FATAL:
            return self._add_logged(report, now)
        if report.process is None or not self._owned(report.process):
            return []
        found = self.add_process(report.pid, report.process, now) if report.pid else []
        waiting = min(
            (w for w in self._records if same_crash(report, w.item)),
            key=lambda w: w.item.time,
            default=None,
        )
        if self._absorbed(report, None, waiting.item.time if waiting else None):
            return found
        if waiting is None:
            self._reports.append(_Waiting(report, now))
            return found
        self._records.remove(waiting)
        return [*found, self._detection(report, waiting.item)]

    def add_record(self, record: SystemRecord, now: float) -> list[Detection]:
        """Take a record of the system, and return the crashes that this settles."""
        self._advance(record.time)
        key = ("record", record.kind, record.process, record.pid, record.time, record.error_type)
        if not self._first_time(key, record.time) or not self._owned(record.process):
            return []
        waiting = min(
            (w for w in self._reports if same_crash(w.item, record)),
            key=lambda w: w.item.time,
            default=None,
        )
        if self._absorbed(None, record, waiting.item.time if waiting else None):
            return []
        if waiting is None:
            self._records.append(_Waiting(record, now))
            return []
        self._reports.remove(waiting)
        return [self._detection(waiting.item, record)]

    def poll(self, now: float) -> list[Detection]:
        """Return what has waited for its counterpart or for its process for the whole grace."""
        due = now - self._grace
        found = [self._detection(w.item, None) for w in self._reports if w.arrived <= due]
        found += [self._detection(None, w.item) for w in self._records if w.arrived <= due]
        self._reports = [w for w in self._reports if w.arrived > due]
        self._records = [w for w in self._records if w.arrived > due]
        # What names no process of the target within the grace is not the target's.
        self._unattributed = [w for w in self._unattributed if w.arrived > due]
        return sorted(found, key=lambda detection: detection.time)

    def flush(self) -> list[Detection]:
        """Return everything held that is known to belong to the target, at the end."""
        found = [self._detection(w.item, None) for w in self._reports]
        found += [self._detection(None, w.item) for w in self._records]
        found += [d for w in self._unattributed if (d := self._attributed(w.item)) is not None]
        self._reports, self._records, self._unattributed = [], [], []
        return sorted(found, key=lambda detection: detection.time)

    def recent_detections(self) -> list[tuple[str, int | None, datetime]]:
        """The process, PID and time of the crashes returned lately, for the reconciliation."""
        return list(self._history)

    # -- internals ---------------------------------------------------------------------------

    def _add_logged(self, report: LogReport, now: float) -> list[Detection]:
        """A non-fatal exception or a StrictMode violation: the log names no process."""
        if report.pid is None:
            return []
        if report.pid in self._processes:
            found = self._attributed(report)
            return [found] if found is not None else []
        self._unattributed.append(_Waiting(report, now))
        if len(self._unattributed) > MAX_HELD:
            del self._unattributed[0]
        return []

    def _attributed(self, report: LogReport) -> Detection | None:
        process = self._processes.get(report.pid) if report.pid is not None else None
        if process is None or not self._owned(process):
            return None
        return Detection(report.kind, report.time, process, report.pid, report, None)

    def _detection(self, report: LogReport | None, record: SystemRecord | None) -> Detection:
        assert report is not None or record is not None
        if report is not None:
            assert report.process is not None
            process, pid, kind, time = report.process, report.pid, report.kind, report.time
            error_type = report.error_type
        else:
            assert record is not None
            process, pid, kind, time = record.process, record.pid, record.kind, record.time
            error_type = record.error_type
        if pid is None and record is not None and report is None:
            pid = record.pid
        self._history.append((process, pid, time))
        self._recent.append(
            _Recent(kind, process, pid, error_type, time, report is not None, record is not None)
        )
        return Detection(kind, time, process, pid, report, record)

    def _absorbed(
        self, report: LogReport | None, record: SystemRecord | None, waiting: datetime | None
    ) -> bool:
        """Whether this is the late counterpart of a crash that was already returned alone.

        It is, when such a crash can be its own and is not newer than `waiting`, the time of the
        oldest signal still held that can be.
        """
        late = min(
            (recent for recent in self._recent if _lacks(recent, report, record)),
            key=lambda recent: recent.time,
            default=None,
        )
        if late is None or (waiting is not None and waiting < late.time):
            return False
        if report is not None:
            late.has_report = True
        else:
            late.has_record = True
        return True

    def _first_time(self, key: tuple[object, ...], time: datetime) -> bool:
        """Whether this report or record has not been seen already, as a replay shows it again."""
        if key in self._seen:
            return False
        self._seen[key] = time
        return True

    def _advance(self, time: datetime) -> None:
        """Move the device clock on, and forget what is too old to matter."""
        if self._latest is None or time > self._latest:
            self._latest = time
        assert self._latest is not None
        while self._recent and self._recent[0].time < self._latest - ABSORB:
            self._recent.popleft()
        if len(self._seen) > 1024:
            horizon = self._latest - REMEMBER
            self._seen = {key: at for key, at in self._seen.items() if at >= horizon}
