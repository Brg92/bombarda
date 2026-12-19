# SPDX-License-Identifier: Apache-2.0
"""Crash reports read from the log stream: Java, native, ANR, non-fatal and StrictMode.

Pure code, with no I/O and no clock of its own (ADR-0050 a, c). `LogScanner` follows the
lines of the `crash`, `main` and `system` buffers and returns a `LogReport` whenever a report
is complete. A report is complete when its block has been quiet for a while, and the caller
supplies the time that this is measured on: the monotonic clock of the loop when live, the
device time of the lines when a sample is replayed.
"""

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from bombarda.domain.crash import CrashKind
from bombarda.domain.stack_trace import StackFrame, StackTrace
from bombarda.infrastructure.platforms.android.logcat_lines import LogLine

QUIET_SECONDS: Final = 0.5  # a block with no new line for this long is complete
MAX_BLOCK_LINES: Final = 2000
MAX_OPEN_BLOCKS: Final = 256
MAX_RAW_CHARS: Final = 20_000

_SIGNALS: Final = {
    "Segmentation fault": "SIGSEGV",
    "Aborted": "SIGABRT",
    "Bus error": "SIGBUS",
    "Floating point exception": "SIGFPE",
    "Illegal instruction": "SIGILL",
    "Trace/breakpoint trap": "SIGTRAP",
    "Bad system call": "SIGSYS",
}
NATIVE_CRASH: Final = "Native crash"
UNKNOWN_CRASH: Final = "Unknown crash"

_FRAME = re.compile(r"^\tat (?P<qualified>[^\s(]+)\((?P<where>[^()]*)\)\s*$")
_HEADER = re.compile(r"^(?P<type>[A-Za-z_$][\w$.]*)(?:: (?P<message>.*))?$", re.DOTALL)
_PROCESS = re.compile(r"^Process: (?P<process>.+?), PID: (?P<pid>\d+)")
_STRICT = re.compile(r"^StrictMode policy violation(?:; ~duration=\d+ ms)?: (?P<type>[\w$.]+)")
_ANR_IN = re.compile(r"^ANR in (?P<process>\S+)")
_NATIVE_HEADER = re.compile(r"pid: (?P<pid>\d+), tid: \d+, name: .*>>> (?P<process>\S+) <<<")
_SIGNAL = re.compile(r"^signal \d+ \((?P<name>[A-Za-z0-9_]+)\)")
_NATIVE_FRAME = re.compile(r"^\s*#\d+ pc (?P<pc>[0-9a-fA-F]+)\s+(?P<rest>.*)$")
_BUILD_ID = re.compile(r"\s*\(BuildId: [0-9a-fA-F]+\)\s*$")
_DELETED = re.compile(r"^\(deleted\)\s*")
_MAP_OFFSET = re.compile(r"^\(offset 0x[0-9a-fA-F]+\)\s*")
_SYMBOL_OFFSET = re.compile(r"\+\d+$")
_ANR_DYNAMIC = re.compile(r"[({]")
_SERVICE = re.compile(r"^(executing service)\b.*$")


@dataclass(frozen=True)
class LogReport:
    """A crash as the log describes it.

    `process` is `None` when the log does not name one (non-fatal exceptions and StrictMode
    violations), and the owner of `pid` then says which app it is.
    """

    kind: CrashKind
    time: datetime
    process: str | None
    pid: int | None
    error_type: str
    stack: StackTrace | None
    raw: str


def signal_for(description: str) -> str:
    """The signal that an `am_crash` description names, or `Native crash` if it names none."""
    return _SIGNALS.get(description.strip(), NATIVE_CRASH)


def anr_category(reason: str) -> str:
    """The reason of an ANR without its dynamic values (ADR-0048)."""
    cut = _ANR_DYNAMIC.search(reason)
    text = (reason[: cut.start()] if cut else reason).strip()
    text = _SERVICE.sub(r"\1", text)
    return text or "ANR"


def deepest_with_frames(trace: StackTrace) -> StackTrace:
    """The trace that signs a crash: the deepest one that has frames, else the outer one."""
    signing = trace
    while trace.cause is not None:
        trace = trace.cause
        if trace.frames:
            signing = trace
    return signing


def parse_frame(qualified: str, where: str) -> StackFrame | None:
    """A managed frame from `pkg.Class.method` and what is in the parentheses."""
    qualified = qualified.rsplit("/", 1)[-1]  # a module prefix: `app//`, `java.base/`
    owner, dot, symbol = qualified.rpartition(".")
    if not dot:
        owner, symbol = qualified, ""
    if not owner:
        return None
    file, _, line = where.partition(":")
    number = int(line) if line.isdigit() and int(line) >= 1 else None
    return StackFrame(owner, symbol or None, file or None, number)


def parse_throwable(lines: Iterable[str]) -> StackTrace | None:
    """The throwable that these lines print, with its chain of causes, or `None`.

    A cause printed as `... N more` keeps the frames that it printed (ADR-0048).
    """
    found: list[tuple[str, list[str], list[StackFrame]]] = []
    for text in lines:
        if frame_match := _FRAME.match(text):
            if found and (frame := parse_frame(frame_match["qualified"], frame_match["where"])):
                found[-1][2].append(frame)
        elif text.startswith("Caused by: "):
            if header := _header(text.removeprefix("Caused by: ")):
                found.append((header[0], [header[1]] if header[1] is not None else [], []))
        elif text.startswith(("\t", " ")):
            continue  # `... N more`, `Suppressed:` and what belongs to them
        elif not found:
            if header := _header(text):
                found.append((header[0], [header[1]] if header[1] is not None else [], []))
        elif not found[-1][2]:
            found[-1][1].append(text)  # the message goes on over several lines
    trace: StackTrace | None = None
    for error_type, message, frames in reversed(found):
        trace = StackTrace(error_type, "\n".join(message) or None, tuple(frames), trace)
    return trace


def _header(text: str) -> tuple[str, str | None] | None:
    match = _HEADER.match(text)
    if match is None:
        return None
    name = match["type"]
    if "." not in name and not name.endswith(("Exception", "Error", "Throwable")):
        return None
    return name, match["message"]


def _raw(lines: Iterable[LogLine]) -> str:
    text = "\n".join(line.message for line in lines)
    return text if len(text) <= MAX_RAW_CHARS else text[:MAX_RAW_CHARS] + "\n[truncated]"


def _java(lines: list[LogLine]) -> list[LogReport]:
    found = next(
        (
            (index, match)
            for index, line in enumerate(lines)
            if (match := _PROCESS.match(line.message))
        ),
        None,
    )
    if found is None:
        return []
    index, match = found
    stack = parse_throwable(candidate.message for candidate in lines[index + 1 :])
    if stack is None:
        return []
    return [
        LogReport(
            CrashKind.JAVA,
            lines[0].time,
            match["process"],
            int(match["pid"]),
            deepest_with_frames(stack).error_type,
            stack,
            _raw(lines),
        )
    ]


def _native_frame(text: str) -> StackFrame | None:
    match = _NATIVE_FRAME.match(text)
    if match is None:
        return None
    rest = _BUILD_ID.sub("", match["rest"])
    path, _, tail = rest.partition(" (")
    tail = f"({tail}" if tail else ""
    if _DELETED.match(tail):
        path, tail = f"{path} (deleted)", _DELETED.sub("", tail)
    tail = _MAP_OFFSET.sub("", tail).strip()
    symbol = None
    if tail.startswith("(") and tail.endswith(")"):
        symbol = _SYMBOL_OFFSET.sub("", tail[1:-1]) or None
    if not path:
        return None
    return StackFrame(path, symbol, offset=int(match["pc"], 16))


def _native(lines: list[LogLine]) -> list[LogReport]:
    process: str | None = None
    pid: int | None = None
    signal: str | None = None
    cause: str | None = None
    frames: list[StackFrame] = []
    in_backtrace = False
    done = False
    for line in lines:
        text = line.message
        if header := _NATIVE_HEADER.search(text):
            process, pid = header["process"], int(header["pid"])
        elif match := _SIGNAL.match(text):
            signal = match["name"]
        elif text.startswith("Cause: "):
            cause = text.removeprefix("Cause: ")
        elif text.strip() == "backtrace:":
            in_backtrace = True
        elif in_backtrace and not done:
            if frame := _native_frame(text):
                frames.append(frame)
            elif frames:
                done = True
    if process is None or signal is None:
        return []
    return [
        LogReport(
            CrashKind.NATIVE,
            lines[0].time,
            process,
            pid,
            signal,
            StackTrace(signal, cause, tuple(frames)),
            _raw(lines),
        )
    ]


def _anr(lines: list[LogLine]) -> list[LogReport]:
    match = _ANR_IN.match(lines[0].message)
    if match is None:
        return []
    pid = None
    reason = ""
    for line in lines[1:]:
        if pid is None and line.message.startswith("PID: ") and line.message[5:].strip().isdigit():
            pid = int(line.message[5:])
        elif not reason and line.message.startswith("Reason: "):
            reason = line.message.removeprefix("Reason: ")
    return [
        LogReport(
            CrashKind.ANR,
            lines[0].time,
            match["process"],
            pid,
            anr_category(reason),
            None,
            _raw(lines),
        )
    ]


def _strict_mode(lines: list[LogLine]) -> list[LogReport]:
    match = _STRICT.match(lines[0].message)
    if match is None:
        return []
    stack = parse_throwable([match["type"], *(line.message for line in lines[1:])])
    if stack is None:
        return []
    return [
        LogReport(
            CrashKind.STRICT_MODE,
            lines[0].time,
            None,
            lines[0].pid,
            match["type"],
            stack,
            _raw(lines),
        )
    ]


def _non_fatal(lines: list[LogLine]) -> list[LogReport]:
    """Every logged throwable of an error-level block: a header followed by frames."""
    segments: list[list[LogLine]] = [[]]
    seen_frames = False
    for line in lines:
        text = line.message
        if _FRAME.match(text):
            seen_frames = True
        elif seen_frames and not text.startswith(("\t", " ", "Caused by: ")):
            segments.append([])  # a new entry of the app begins
            seen_frames = False
        segments[-1].append(line)
    reports: list[LogReport] = []
    for segment in segments:
        stack = parse_throwable(line.message for line in segment)
        if stack is None or not any(_has_frames(stack)):
            continue
        reports.append(
            LogReport(
                CrashKind.NON_FATAL,
                segment[0].time,
                None,
                segment[0].pid,
                deepest_with_frames(stack).error_type,
                stack,
                _raw(segment),
            )
        )
    return reports


def _has_frames(trace: StackTrace | None) -> Iterable[bool]:
    while trace is not None:
        yield bool(trace.frames)
        trace = trace.cause


_Key = tuple[CrashKind, int, int, str]
_FINISH: Final[dict[CrashKind, Callable[[list[LogLine]], list[LogReport]]]] = {
    CrashKind.JAVA: _java,
    CrashKind.NATIVE: _native,
    CrashKind.ANR: _anr,
    CrashKind.STRICT_MODE: _strict_mode,
    CrashKind.NON_FATAL: _non_fatal,
}


def _any_pid(_pid: int) -> bool:
    return True


class _Block:
    def __init__(self, line: LogLine, now: float) -> None:
        self.lines = [line]
        self.seen = now


class LogScanner:
    """Follows a log stream and returns the reports in it.

    Lines of one thread and one tag belong to one block. `wants_pid` says whether a PID can
    be an app of interest, so that non-fatal blocks of other apps are not even kept.
    """

    def __init__(
        self, quiet: float = QUIET_SECONDS, wants_pid: Callable[[int], bool] | None = None
    ) -> None:
        self._quiet = quiet
        self._wants_pid: Callable[[int], bool] = wants_pid or _any_pid
        self._blocks: dict[_Key, _Block] = {}

    def feed(self, line: LogLine, now: float) -> list[LogReport]:
        """Take one line, and return the reports that this completes."""
        reports = self.close_quiet(now)
        route = self._route(line)
        if route is None:
            return reports
        key, opens = route
        block = self._blocks.get(key)
        if block is not None and (opens or len(block.lines) >= MAX_BLOCK_LINES):
            reports += self._close(key)
            block = None
        if block is None:
            if not opens and key[0] is not CrashKind.NON_FATAL:
                return reports
            if len(self._blocks) >= MAX_OPEN_BLOCKS:
                oldest = min(self._blocks, key=lambda k: self._blocks[k].seen)
                reports += self._close(oldest)
            self._blocks[key] = _Block(line, now)
        else:
            block.lines.append(line)
            block.seen = now
        return reports

    def close_quiet(self, now: float) -> list[LogReport]:
        """Return the reports of the blocks that have had no line for the quiet time."""
        due = [key for key, block in self._blocks.items() if now - block.seen >= self._quiet]
        return [report for key in due for report in self._close(key)]

    def abandon(self) -> datetime | None:
        """Forget the open blocks, which a restart replays, and return the earliest start."""
        starts = [block.lines[0].time for block in self._blocks.values()]
        self._blocks.clear()
        return min(starts, default=None)

    def flush(self) -> list[LogReport]:
        """Return the reports of every open block, at the end of a stream."""
        return [report for key in list(self._blocks) for report in self._close(key)]

    def _close(self, key: _Key) -> list[LogReport]:
        block = self._blocks.pop(key)
        return _FINISH[key[0]](block.lines)

    def _route(self, line: LogLine) -> tuple[_Key, bool] | None:
        """The block that a line belongs to, and whether the line opens a new one."""
        tag, level, message = line.tag, line.level, line.message
        if tag == "AndroidRuntime":
            if level != "E":
                return None
            key = (CrashKind.JAVA, line.pid, line.tid, tag)
            return key, message.startswith("FATAL EXCEPTION")
        if tag == "DEBUG":
            key = (CrashKind.NATIVE, line.pid, line.tid, tag)
            return key, key not in self._blocks or message.startswith("*** *** ***")
        if tag == "ActivityManager":
            if level != "E":
                return None
            return (CrashKind.ANR, line.pid, line.tid, tag), message.startswith("ANR in ")
        if tag == "StrictMode":
            if level != "D" or not self._wants_pid(line.pid):
                return None
            return (CrashKind.STRICT_MODE, line.pid, line.tid, tag), bool(_STRICT.match(message))
        if level == "E" and tag != "libc" and self._wants_pid(line.pid):
            return (CrashKind.NON_FATAL, line.pid, line.tid, tag), False
        return None
