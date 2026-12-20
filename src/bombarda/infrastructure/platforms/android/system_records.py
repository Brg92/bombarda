# SPDX-License-Identifier: Apache-2.0
"""The records of the `events` buffer that count the crashes (S-01, S-03, ADR-0050 a).

`am_crash` and `am_anr` are the system's own count: they have no stack, and the log report has
no count that can be trusted under load. Pure code with no I/O.
"""

from dataclasses import dataclass
from datetime import datetime

from bombarda.domain.crash import CrashKind
from bombarda.infrastructure.platforms.android.crash_reports import (
    UNKNOWN_CRASH,
    anr_category,
    signal_for,
)
from bombarda.infrastructure.platforms.android.logcat_lines import LogLine

_NATIVE_CLASS = "Native crash"


@dataclass(frozen=True)
class SystemRecord:
    """A crash or an ANR as the system counted it.

    `pid` is `None` for a native crash: the PID of its record is the system server's.
    `error_type` is already the name that the log report of the same crash gets (ADR-0048).
    `detail` is what the record says besides: a message, a description or a reason.
    """

    kind: CrashKind
    time: datetime
    process: str
    pid: int | None
    error_type: str
    detail: str


@dataclass(frozen=True)
class ProcessStart:
    pid: int
    process: str


def parse_system_record(line: LogLine) -> SystemRecord | None:
    """Read an `am_crash` or `am_anr` entry, or return `None` for anything else."""
    if line.tag == "am_crash":
        return _crash(line)
    if line.tag == "am_anr":
        return _anr(line)
    return None


def parse_process_start(line: LogLine) -> ProcessStart | None:
    """Read an `am_proc_start` entry: `[user,pid,uid,process,type,{component}]`."""
    fields = _fields(line, "am_proc_start", 5)
    if fields is None or not fields[1].isdigit() or not fields[3]:
        return None
    return ProcessStart(int(fields[1]), fields[3])


def _fields(line: LogLine, tag: str, count: int) -> list[str] | None:
    """The first `count` fields of a bracketed record and the rest in one last field."""
    if line.tag != tag:
        return None
    text = line.message.strip()
    if not (text.startswith("[") and text.endswith("]")):
        return None
    fields = text[1:-1].split(",", count)
    return fields if len(fields) > count - 1 else None


def _crash(line: LogLine) -> SystemRecord | None:
    """`[pid,user,process,flags,class,message...,file,line(,extra)]`.

    Android 16 appends one number to what Android 10 prints, and the message may hold commas,
    so the fields at the end are told apart by being numbers.
    """
    fields = _fields(line, "am_crash", 5)
    if fields is None or not fields[0].isdigit() or not fields[2]:
        return None
    pid, process, error_class = int(fields[0]), fields[2], fields[4]
    detail = _message(fields[5] if len(fields) > 5 else "")
    if error_class == _NATIVE_CLASS:
        return SystemRecord(CrashKind.NATIVE, line.time, process, None, signal_for(detail), detail)
    return SystemRecord(
        CrashKind.JAVA, line.time, process, pid, error_class or UNKNOWN_CRASH, detail
    )


def _message(rest: str) -> str:
    parts = rest.split(",")
    if len(parts) >= 3 and parts[-1].isdigit() and parts[-2].isdigit():
        del parts[-3:]
    elif len(parts) >= 2 and parts[-1].isdigit():
        del parts[-2:]
    return ",".join(parts)


def _anr(line: LogLine) -> SystemRecord | None:
    """`[user,pid,process,flags,reason]`."""
    fields = _fields(line, "am_anr", 4)
    if fields is None or not fields[1].isdigit() or not fields[2]:
        return None
    reason = fields[4] if len(fields) > 4 else ""
    return SystemRecord(
        CrashKind.ANR, line.time, fields[2], int(fields[1]), anr_category(reason), reason
    )
