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
_EXIT_ENTRY = re.compile(r"^\s*ApplicationExitInfo #\d+:")
_EXIT_END = re.compile(r"^\s*package:")
_EXIT_TIME = re.compile(r"\btimestamp=(?P<time>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d(?:\.\d+)?)")
_EXIT_PID = re.compile(r"\bpid=(?P<pid>\d+)")
_EXIT_PROCESS = re.compile(r"\bprocess=(?P<process>\S+)")
_EXIT_REASON = re.compile(r"\breason=(?P<reason>\d+)")
_EXIT_STATUS = re.compile(r"\bstatus=(?P<status>-?\d+)")
# Up to ` state=` where the fields share a line (Android 16), else to the end of the line (11).
_EXIT_DESCRIPTION = re.compile(r"\bdescription=(?P<text>.*?)(?: state=|$)", re.MULTILINE)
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
    """The entries of `dumpsys activity exit-info`; a device that has none gives no entries.

    Android 16 prints the fields of an entry a few to a line, Android 11 one to a line, so an
    entry is read as a block of text and each field is searched for in it.
    """
    records: list[ExitRecord] = []
    for entry in _exit_entries(text):
        found = (
            _EXIT_TIME.search(entry),
            _EXIT_PID.search(entry),
            _EXIT_PROCESS.search(entry),
            _EXIT_REASON.search(entry),
            _EXIT_STATUS.search(entry),
            _EXIT_DESCRIPTION.search(entry),
        )
        time_, pid, process, reason, status, description = found
        if time_ is None or pid is None or process is None or reason is None:
            continue
        time = _utc(time_["time"], offset)
        if time is None:
            continue
        records.append(
            ExitRecord(
                time,
                int(pid["pid"]),
                process["process"],
                int(reason["reason"]),
                int(status["status"]) if status else 0,
                description["text"] if description else "",
            )
        )
    return records


def _exit_entries(text: str) -> list[str]:
    entries: list[list[str]] = []
    current: list[str] | None = None
    for line in text.splitlines():
        if _EXIT_ENTRY.match(line):
            current = []
            entries.append(current)
        elif _EXIT_END.match(line):
            current = None
        elif current is not None:
            current.append(line)
    return ["\n".join(lines) for lines in entries]
