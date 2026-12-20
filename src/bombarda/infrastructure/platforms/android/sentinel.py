# SPDX-License-Identifier: Apache-2.0
"""The crash sentinel of Android (ADR-0050).

A watch reads two unfiltered live `logcat` streams of the device, one of the `crash`, `main`
and `system` buffers and one of the `events` buffer, merges the report and the record of each
crash, attributes it to the target package, and restarts a stream that ends. What it cannot
read while a stream is down it reports as a `CaptureGap`. The rules are those of the ADR and
the state machine §5.3; this module only runs them.

The watch starts no process: it asks `CrashSources` for streams and reads. A clock is passed
in so that a test moves time by hand.
"""

import asyncio
import contextlib
from collections.abc import AsyncIterator, Coroutine, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Final, Protocol

from bombarda.domain.crash import CaptureGap, CrashEvent, CrashKind
from bombarda.domain.errors import DeviceUnavailable, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import CrashSentinel, CrashWatch
from bombarda.domain.secret import Placeholder, Secret
from bombarda.domain.stack_trace import StackTrace
from bombarda.infrastructure.platforms.android.crash_events import detected_event, system_event
from bombarda.infrastructure.platforms.android.crash_merger import CrashMerger, Detection
from bombarda.infrastructure.platforms.android.crash_reports import LogScanner
from bombarda.infrastructure.platforms.android.crash_sources import (
    EVENT_BUFFERS,
    LOG_BUFFERS,
    CrashSources,
    LogStream,
)
from bombarda.infrastructure.platforms.android.device_dumps import (
    AnrDump,
    parse_dropbox_anrs,
    parse_exit_info,
)
from bombarda.infrastructure.platforms.android.logcat_lines import (
    LogLine,
    TimeReference,
    parse_log_line,
)
from bombarda.infrastructure.platforms.android.system_records import (
    parse_process_start,
    parse_system_record,
)

TICK_SECONDS: Final = 0.1  # how often what waits for the grace or for the quiet is looked at
STABLE_SECONDS: Final = 5.0  # a restarted stream that lives this long was not a failed restart
MAX_FAILED_RESTARTS: Final = 3  # state machine T23; the waits between them are 1 s and 2 s
SETTLE_SECONDS: Final = 3.0  # what a restart replays has arrived by then: grace, quiet and a margin
DROPBOX_READS: Final = 3  # the dropbox entry of an ANR comes some seconds after it: 0 s, 2 s, 4 s
DROPBOX_INTERVAL: Final = 2.0
DROPBOX_WINDOW: Final = timedelta(seconds=60)  # the entry is written after the ANR is recorded
FATAL_KINDS: Final = frozenset(
    {CrashKind.JAVA, CrashKind.NATIVE, CrashKind.ANR}
)  # what a gap counts
EXIT_INFO_WINDOW: Final = timedelta(seconds=2)  # how far apart `exit-info` and a record may be


class Clock(Protocol):
    """The monotonic clock of the loop, and a sleep that goes with it."""

    def now(self) -> float: ...

    async def sleep(self, seconds: float) -> None: ...


class LoopClock:
    def now(self) -> float:
        return asyncio.get_running_loop().time()

    async def sleep(self, seconds: float) -> None:
        await asyncio.sleep(seconds)


@dataclass
class _Stream:
    name: str
    buffers: str
    last: float = 0.0  # device time of the last line read, in seconds since 1970
    stream: LogStream | None = None
    started: float = 0.0


@dataclass
class _Gap:
    start: datetime
    pending: set[str]
    found: list[datetime] = field(default_factory=list[datetime])
    finishing: "asyncio.Task[None] | None" = None


def _utc(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch, UTC)


class AndroidCrashWatch(CrashWatch):
    def __init__(
        self,
        sources: CrashSources,
        clock: Clock,
        device: DeviceId,
        app: PackageName,
        secrets: Mapping[Placeholder, Secret],
    ) -> None:
        self._sources = sources
        self._clock = clock
        self._device = device
        self._app = app
        self._secrets = dict(secrets)
        self._merger = CrashMerger(self._owned)
        self._scanner = LogScanner(wants_pid=self._merger.wants_pid)
        self._streams = (_Stream("logs", LOG_BUFFERS), _Stream("events", EVENT_BUFFERS))
        self._queue: asyncio.Queue[CrashEvent | CaptureGap | DeviceUnavailable | None] = (
            asyncio.Queue()
        )
        self._tasks: set[asyncio.Task[None]] = set()
        self._enriching: dict[asyncio.Task[None], Detection] = {}
        self._offset = timedelta()
        self._closed = False
        self._gap: _Gap | None = None
        self._start = datetime.min.replace(tzinfo=UTC)
        self._reference = TimeReference(1970, timedelta())

    # -- the port ----------------------------------------------------------------------------

    def events(self) -> AsyncIterator[CrashEvent | CaptureGap]:
        return self._iterate()

    async def close(self) -> None:
        await self._shutdown(None)

    async def _iterate(self) -> AsyncIterator[CrashEvent | CaptureGap]:
        while (item := await self._queue.get()) is not None:
            if isinstance(item, DeviceUnavailable):
                raise item
            yield item
        # Left in place, so that any other iteration ends too.
        self._queue.put_nowait(None)

    # -- start -------------------------------------------------------------------------------

    async def start(self) -> None:
        """Read the clock of the device and start both streams from that instant (ADR-0050 d)."""
        reading = await self._sources.device_clock(self._device)
        self._start = _utc(reading.epoch)
        self._offset = reading.offset
        self._reference = TimeReference(
            (self._start + reading.offset).year,
            reading.offset,
        )
        if not await self._sources.server_answers():
            raise DeviceUnavailable("the adb server does not answer")
        now = self._clock.now()
        running: Mapping[int, str] = {}
        with contextlib.suppress(PortError):
            running = await self._sources.running_processes(self._device)
        for pid, process in running.items():
            self._merger.add_process(pid, process, now)
        try:
            for stream in self._streams:
                stream.last = reading.epoch
                stream.stream = await self._sources.open_stream(
                    self._device, stream.buffers, reading.epoch
                )
                stream.started = now
        except BaseException:
            await self._close_streams()
            raise
        for stream in self._streams:
            self._spawn(self._pump(stream))
        self._spawn(self._tick())

    # -- reading -----------------------------------------------------------------------------

    async def _pump(self, state: _Stream) -> None:
        """Read one stream, and start it again when it ends."""
        failures = 0
        try:
            while not self._closed:
                lines = await self._read(state)
                if self._closed:
                    return
                lived = self._clock.now() - state.started
                failures = 0 if lines or lived >= STABLE_SECONDS else failures + 1
                self._interrupt(state)
                while True:
                    if failures >= MAX_FAILED_RESTARTS:
                        raise DeviceUnavailable(f"the {state.name} stream cannot be restarted")
                    if failures:
                        await self._clock.sleep(float(failures))
                    try:
                        await self._restart(state)
                        break
                    except PortError:
                        failures += 1
                self._resume(state)
        except DeviceUnavailable as error:
            await self._shutdown(error)

    async def _read(self, state: _Stream) -> int:
        stream = state.stream
        assert stream is not None
        count = 0
        try:
            async for text in stream.lines():
                if self._on_line(state, text):
                    count += 1
        except PortError:
            pass  # the stream broke: it ends, and the restart decides what comes next
        finally:
            state.stream = None
            with contextlib.suppress(Exception):
                await stream.close()
        return count

    async def _restart(self, state: _Stream) -> None:
        if not await self._sources.server_answers():
            raise DeviceUnavailable("the adb server does not answer")
        since = state.last
        if state.name == "logs" and (open_since := self._scanner.abandon()) is not None:
            since = min(since, open_since.timestamp())
        state.stream = await self._sources.open_stream(self._device, state.buffers, since)
        state.started = self._clock.now()

    def _on_line(self, state: _Stream, text: str) -> bool:
        line = parse_log_line(text, self._reference)
        if line is None:
            return False
        state.last = max(state.last, line.time.timestamp())
        if line.time < self._start:
            return True  # older than the watch: logcat replays from the second, not the instant
        now = self._clock.now()
        self._emit(self._on_log(line, now) if state.name == "logs" else self._on_event(line, now))
        return True

    def _on_log(self, line: LogLine, now: float) -> list[Detection]:
        found: list[Detection] = []
        for report in self._scanner.feed(line, now):
            found += self._merger.add_report(report, now)
        return found

    def _on_event(self, line: LogLine, now: float) -> list[Detection]:
        if record := parse_system_record(line):
            return self._merger.add_record(record, now)
        if start := parse_process_start(line):
            return self._merger.add_process(start.pid, start.process, now)
        return []

    async def _tick(self) -> None:
        """Let the grace and the quiet of what waits run out."""
        while True:
            await self._clock.sleep(TICK_SECONDS)
            now = self._clock.now()
            found: list[Detection] = []
            for report in self._scanner.close_quiet(now):
                found += self._merger.add_report(report, now)
            self._emit(found + self._merger.poll(now))

    def _owned(self, process: str) -> bool:
        name = self._app.value
        return process == name or process.startswith(f"{name}:")

    # -- what leaves the watch ---------------------------------------------------------------

    def _emit(self, found: list[Detection], *, enrich: bool = True) -> None:
        for detection in found:
            if self._gap is not None and detection.kind in FATAL_KINDS:
                self._gap.found.append(detection.time)
            if enrich and detection.kind is CrashKind.ANR:
                self._enriching[self._spawn(self._enrich(detection))] = detection
            else:
                self._queue.put_nowait(detected_event(self._app, detection, self._secrets))

    async def _enrich(self, detection: Detection) -> None:
        """Give an ANR the stack of its main thread, if the device has it; it is yielded anyway."""
        stack: StackTrace | None = None
        try:
            stack = await self._anr_stack(detection)
        finally:
            if (task := asyncio.current_task()) is not None:
                self._enriching.pop(task, None)
            self._queue.put_nowait(detected_event(self._app, detection, self._secrets, stack))

    async def _anr_stack(self, detection: Detection) -> StackTrace | None:
        for attempt in range(DROPBOX_READS):
            if attempt:
                await self._clock.sleep(DROPBOX_INTERVAL)
            try:
                text = await self._sources.read_dropbox(self._device)
            except PortError:
                return None  # a read that fails costs the stack, never the crash
            dump = self._entry_of(parse_dropbox_anrs(text, self._offset), detection)
            if dump is not None and dump.frames:
                return StackTrace(detection.error_type, None, dump.frames)
        return None

    @staticmethod
    def _entry_of(dumps: list[AnrDump], detection: Detection) -> AnrDump | None:
        """The entry of the process, the PID and the time of the ANR."""
        candidates = [
            dump
            for dump in dumps
            if dump.process == detection.process
            and (detection.pid is None or dump.pid == detection.pid)
            and abs(dump.time - detection.time) <= DROPBOX_WINDOW
        ]
        return min(candidates, key=lambda dump: abs(dump.time - detection.time), default=None)

    # -- gaps --------------------------------------------------------------------------------

    def _interrupt(self, state: _Stream) -> None:
        last = _utc(state.last)
        if self._gap is None:
            self._gap = _Gap(last, {state.name})
            return
        self._gap.start = min(self._gap.start, last)
        self._gap.pending.add(state.name)
        if self._gap.finishing is not None:
            self._gap.finishing.cancel()
            self._gap.finishing = None

    def _resume(self, state: _Stream) -> None:
        gap = self._gap
        if gap is None:
            return
        gap.pending.discard(state.name)
        if not gap.pending:
            gap.finishing = self._spawn(self._finish_gap(gap))

    async def _finish_gap(self, gap: _Gap) -> None:
        """Say when the capture resumed, wait for what it replays and report the gap."""
        try:
            reading = await self._sources.device_clock(self._device)
            end = max(gap.start, _utc(reading.epoch))
            await self._clock.sleep(SETTLE_SECONDS)
        except DeviceUnavailable as error:
            await self._shutdown(error)
            return
        except PortError:
            end = max([gap.start, *gap.found])
        if self._enriching:
            await asyncio.wait(set(self._enriching))
        found = await self._exit_info_events(gap, end)
        if self._closed:
            return
        self._gap = None
        reconciled = sum(1 for time in gap.found if gap.start <= time <= end) + len(found)
        for event in found:
            self._queue.put_nowait(event)
        self._queue.put_nowait(CaptureGap(gap.start, end, reconciled))

    async def _exit_info_events(self, gap: _Gap, end: datetime) -> list[CrashEvent]:
        """The crashes of the gap that `exit-info` knows and the capture did not see."""
        try:
            text = await self._sources.read_exit_info(self._device)
        except PortError:
            return []
        if text is None:
            return []  # Android 10 has no `exit-info`
        known = self._merger.recent_detections()
        events: list[CrashEvent] = []
        for exit_record in parse_exit_info(text, self._offset):
            kind = exit_record.kind
            if kind is None or not self._owned(exit_record.process):
                continue
            if not gap.start <= exit_record.time <= end:
                continue
            if any(
                process == exit_record.process
                and (pid == exit_record.pid or abs(time - exit_record.time) <= EXIT_INFO_WINDOW)
                for process, pid, time in known
            ):
                continue
            events.append(
                system_event(
                    self._app,
                    kind,
                    exit_record.process,
                    exit_record.pid,
                    exit_record.time,
                    exit_record.error_type,
                    f"exit-info: reason={exit_record.reason} status={exit_record.status} "
                    f"{exit_record.description}".strip(),
                    self._secrets,
                )
            )
        return events

    # -- the end -----------------------------------------------------------------------------

    async def _shutdown(self, error: DeviceUnavailable | None) -> None:
        """Stop reading, give what was captured, and end (or raise `error`) the iteration."""
        if self._closed:
            return
        self._closed = True
        current = asyncio.current_task()
        tasks = [task for task in self._tasks if task is not current]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await self._close_streams()
        for detection in self._enriching.values():  # an ANR whose lookup never started
            self._queue.put_nowait(detected_event(self._app, detection, self._secrets))
        self._enriching.clear()
        now = self._clock.now()
        found: list[Detection] = []
        for report in self._scanner.flush():
            found += self._merger.add_report(report, now)
        self._emit(found + self._merger.flush(), enrich=False)
        if error is not None:
            self._queue.put_nowait(error)
        self._queue.put_nowait(None)

    async def _close_streams(self) -> None:
        for state in self._streams:
            stream, state.stream = state.stream, None
            if stream is not None:
                with contextlib.suppress(Exception):
                    await stream.close()

    def _spawn(self, coroutine: Coroutine[Any, Any, None]) -> "asyncio.Task[None]":
        task = asyncio.get_running_loop().create_task(coroutine)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task


class AndroidCrashSentinel(CrashSentinel):
    def __init__(self, sources: CrashSources, clock: Clock | None = None) -> None:
        self._sources = sources
        self._clock = clock or LoopClock()

    async def open(
        self, device: DeviceId, app: PackageName, secrets: Mapping[Placeholder, Secret]
    ) -> CrashWatch:
        watch = AndroidCrashWatch(self._sources, self._clock, device, app, secrets)
        await watch.start()
        return watch
