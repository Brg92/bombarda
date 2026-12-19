# SPDX-License-Identifier: Apache-2.0
"""What the device keeps of its crashes, read after the fact: dropbox and `exit-info` (ADR-0050 g).

Pure parsers, with no I/O. Both print the time of the device's zone, so the caller gives the
offset that it read from the device and gets UTC back.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final

from bombarda.domain.crash import CrashKind
from bombarda.domain.stack_trace import StackFrame
from bombarda.infrastructure.platforms.android.crash_reports import (
    NATIVE_CRASH,
    anr_category,
    parse_frame,
)

REASON_CRASH: Final = 4  # ApplicationExitInfo.REASON_CRASH
REASON_CRASH_NATIVE: Final = 5
REASON_ANR: Final = 6

_SIGNAL_NAMES: Final = {
    4: "SIGILL",
    5: "SIGTRAP",
    6: "SIGABRT",
    7: "SIGBUS",
    8: "SIGFPE",
    11: "SIGSEGV",
    31: "SIGSYS",
}
_ENTRY_HEADING = re.compile(r"^(?P<time>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) data_app_anr\b")
_SEPARATOR = re.compile(r"^={20,}$")
_PID_SECTION = re.compile(r"^----- pid (?P<pid>\d+) at ")
_THREAD_FRAME = re.compile(r"^\s+at (?P<qualified>[^\s(]+)\((?P<where>[^()]*)\)\s*$")
_EXIT_HEAD = re.compile(
    r"timestamp=(?P<time>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3}) pid=(?P<pid>\d+)"
)
_EXIT_REASON = re.compile(
    r"process=(?P<process>\S+) reason=(?P<reason>\d+) .*?status=(?P<status>-?\d+)"
)
_EXIT_DESCRIPTION = re.compile(r"description=(?P<text>.*?) state=")
_AFTER_ERROR = "user request after error: "


@dataclass(frozen=True)
class AnrDump:
    """An ANR entry of dropbox with the frames of the main thread of the process that hung."""

    time: datetime
    process: str
    pid: int
    frames: tuple[StackFrame, ...]


@dataclass(frozen=True)
class ExitRecord:
    """An entry of `exit-info`: how a process ended, by crash or ANR."""

    time: datetime
    pid: int
    process: str
    reason: int
    status: int
    description: str

    @property
    def kind(self) -> CrashKind | None:
        """The kind of failure, or `None` for an end that is not one (a stop, a low memory)."""
        return {
            REASON_CRASH: CrashKind.JAVA,
            REASON_CRASH_NATIVE: CrashKind.NATIVE,
            REASON_ANR: CrashKind.ANR,
        }.get(self.reason)

    @property
    def error_type(self) -> str:
        """The name that the log report of the same crash would have (ADR-0048)."""
        if self.reason == REASON_CRASH_NATIVE:
            return _SIGNAL_NAMES.get(self.status, NATIVE_CRASH)
        if self.reason == REASON_ANR:
            return anr_category(self.description.removeprefix(_AFTER_ERROR))
        return "Unknown crash"


def _utc(text: str, offset: timedelta) -> datetime | None:
    for form in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return (datetime.strptime(text, form) - offset).replace(tzinfo=UTC)
        except ValueError:
            continue
    return None


def parse_dropbox_anrs(text: str, offset: timedelta) -> list[AnrDump]:
    """The ANR entries of `dumpsys dropbox --print data_app_anr`, newest information first."""
    dumps: list[AnrDump] = []
    for entry in _entries(text):
        heading = _ENTRY_HEADING.match(entry[0]) if entry else None
        time = _utc(heading["time"], offset) if heading else None
        process = next((x[len("Process: ") :] for x in entry if x.startswith("Process: ")), None)
        pid_text = next((x[len("PID: ") :] for x in entry if x.startswith("PID: ")), "")
        if time is None or process is None or not pid_text.strip().isdigit():
            continue
        pid = int(pid_text)
        dumps.append(AnrDump(time, process.strip(), pid, _main_thread(entry, pid)))
    return dumps


def _entries(text: str) -> list[list[str]]:
    entries: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if _SEPARATOR.match(line):
            current = []
            entries.append(current)
        elif current is not None:
            current.append(line)
    return entries


def _main_thread(entry: list[str], pid: int) -> tuple[StackFrame, ...]:
    """The frames of `"main"` in the section of the process, not of the others that were dumped."""
    in_process = in_main = False
    frames: list[StackFrame] = []
    for line in entry:
        if section := _PID_SECTION.match(line):
            if in_main:
                break
            in_process = int(section["pid"]) == pid
        elif in_process and line.startswith('"main" '):
            in_main = True
        elif in_main and line.startswith('"'):
            break
        elif in_main and (frame := _THREAD_FRAME.match(line)):
            parsed = parse_frame(frame["qualified"], frame["where"])
            if parsed is not None:
                frames.append(parsed)
    return tuple(frames)


def parse_exit_info(text: str, offset: timedelta) -> list[ExitRecord]:
    """The entries of `dumpsys activity exit-info`; a device that has none gives no entries."""
    records: list[ExitRecord] = []
    head: re.Match[str] | None = None
    reason: re.Match[str] | None = None
    for line in text.splitlines():
        if match := _EXIT_HEAD.search(line):
            head, reason = match, None
        elif head is not None and reason is None and (match := _EXIT_REASON.search(line)):
            reason = match
        elif head is not None and reason is not None and (match := _EXIT_DESCRIPTION.search(line)):
            time = _utc(head["time"], offset)
            if time is not None:
                records.append(
                    ExitRecord(
                        time,
                        int(head["pid"]),
                        reason["process"],
                        int(reason["reason"]),
                        int(reason["status"]),
                        match["text"],
                    )
                )
            head = reason = None
    return records
