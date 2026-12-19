# SPDX-License-Identifier: Apache-2.0
"""The crash watch of Android over scripted streams and a clock that moves by hand."""

import asyncio
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from typing import Final

import pytest

from bombarda.domain.crash import CaptureGap, CrashEvent, CrashKind, CrashSource
from bombarda.domain.errors import CaptureFailed, DeviceUnavailable
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import CrashWatch
from bombarda.domain.secret import Placeholder, Secret
from bombarda.infrastructure.platforms.android.crash_sources import EVENT_BUFFERS, LOG_BUFFERS
from bombarda.infrastructure.platforms.android.sentinel import AndroidCrashSentinel
from tests.fakes.clock import ManualClock, let_tasks_run
from tests.fakes.crash_sources import FakeCrashSources, FakeLogStream

pytestmark = pytest.mark.asyncio

APP: Final = PackageName("com.example.app")
DEVICE: Final = DeviceId("emulator-5554")
START: Final = 1_800_000_000.0
NPE: Final = "java.lang.NullPointerException"


def line(
    at: float, pid: int, tag: str, message: str, level: str = "E", tid: int | None = None
) -> str:
    """One line as `logcat -v threadtime -v epoch` prints it."""
    return f"{START + at:14.3f} {pid:5d} {tid or pid:5d} {level} {tag:<8}: {message}"


def java_report(
    at: float, pid: int = 100, process: str = APP.value, message: str = "boom"
) -> list[str]:
    return [
        line(at, pid, "AndroidRuntime", "FATAL EXCEPTION: main"),
        line(at, pid, "AndroidRuntime", f"Process: {process}, PID: {pid}"),
        line(at, pid, "AndroidRuntime", f"{NPE}: {message}"),
        line(at, pid, "AndroidRuntime", "\tat com.example.app.Main.run(Main.java:12)"),
        line(at, pid, "AndroidRuntime", "\tat android.os.Handler.handle(Handler.java:5)"),
    ]


def crash_record(at: float, pid: int = 100, process: str = APP.value, message: str = "boom") -> str:
    return line(at, 759, "am_crash", f"[{pid},0,{process},8,{NPE},{message},Main.java,12,0]", "I")


def process_start(at: float, pid: int, process: str) -> str:
    return line(at, 759, "am_proc_start", f"[0,{pid},10228,{process},activity,{{a/b}}]", "I")


class Collector:
    """Reads a watch in the background, as the application does."""

    def __init__(self, watch: CrashWatch) -> None:
        self.items: list[CrashEvent | CaptureGap] = []
        self.error: DeviceUnavailable | None = None
        self.ended = False
        self.task = asyncio.get_running_loop().create_task(self._run(watch.events()))

    async def _run(self, events: AsyncIterator[CrashEvent | CaptureGap]) -> None:
        try:
            async for item in events:
                self.items.append(item)
        except DeviceUnavailable as error:
            self.error = error
        self.ended = True

    @property
    def crashes(self) -> list[CrashEvent]:
        return [item for item in self.items if isinstance(item, CrashEvent)]

    @property
    def gaps(self) -> list[CaptureGap]:
        return [item for item in self.items if isinstance(item, CaptureGap)]


class Rig:
    def __init__(self) -> None:
        self.sources = FakeCrashSources(START)
        self.clock = ManualClock()
        self.sentinel = AndroidCrashSentinel(self.sources, self.clock)

    async def watch(self, secrets: dict[Placeholder, Secret] | None = None) -> CrashWatch:
        return await self.sentinel.open(DEVICE, APP, secrets or {})

    @property
    def logs(self) -> FakeLogStream:
        return self.sources.latest(LOG_BUFFERS)

    @property
    def events(self) -> FakeLogStream:
        return self.sources.latest(EVENT_BUFFERS)

    def device_now(self, seconds: float) -> None:
        self.sources.epoch = START + seconds


@pytest.fixture
def rig() -> Rig:
    return Rig()


# --- open ---------------------------------------------------------------------------------


async def test_open_starts_both_streams_unfiltered_from_the_instant_of_the_device(
    rig: Rig,
) -> None:
    watch = await rig.watch()

    assert [(o.buffers, o.since) for o in rig.sources.opened] == [
        ("crash,main,system", START),
        ("events", START),
    ]
    await watch.close()


async def test_open_reads_the_processes_that_run(rig: Rig) -> None:
    rig.sources.processes = {55: APP.value, 56: "com.other"}
    watch = await rig.watch()
    collector = Collector(watch)

    rig.logs.push(
        line(1, 55, "App", "handled"),
        line(1, 55, "App", "java.lang.IllegalStateException: x"),
        line(1, 55, "App", "\tat a.B.c(B.java:1)"),
        line(1, 56, "App", "java.lang.IllegalStateException: x"),
        line(1, 56, "App", "\tat a.B.c(B.java:1)"),
    )
    await rig.clock.advance(5)
    await watch.close()

    assert [(c.kind, c.pid) for c in collector.crashes] == [(CrashKind.NON_FATAL, 55)]


async def test_open_still_works_when_the_process_list_cannot_be_read(rig: Rig) -> None:
    rig.sources.fail_reads = True

    watch = await rig.watch()

    assert len(rig.sources.opened) == 2
    await watch.close()


async def test_open_fails_on_a_device_that_cannot_be_reached(rig: Rig) -> None:
    rig.sources.unreachable = True

    with pytest.raises(DeviceUnavailable):
        await rig.watch()

    assert rig.sources.opened == []


async def test_open_never_starts_a_stream_when_the_adb_server_does_not_answer(rig: Rig) -> None:
    rig.sources.answers = False

    with pytest.raises(DeviceUnavailable):
        await rig.watch()

    assert rig.sources.opened == []


async def test_open_closes_the_first_stream_if_the_second_cannot_start(rig: Rig) -> None:
    rig.sources.refusals = 0

    original = rig.sources.open_stream
    calls = 0

    async def second_fails(device: DeviceId, buffers: str, since: float) -> FakeLogStream:
        nonlocal calls
        calls += 1
        if calls == 2:
            raise DeviceUnavailable("the second stream exited at once")
        return await original(device, buffers, since)

    rig.sources.open_stream = second_fails  # type: ignore[method-assign]

    with pytest.raises(DeviceUnavailable):
        await rig.watch()

    assert [o.stream.closed for o in rig.sources.opened] == [1]


# --- crashes ------------------------------------------------------------------------------


async def test_a_java_crash_is_one_event_with_the_stack_of_the_log_and_the_count_of_the_system(
    rig: Rig,
) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.logs.push(*java_report(5.0))
    rig.events.push(crash_record(5.003))
    await rig.clock.advance(1.0)

    [crash] = collector.crashes
    assert (crash.kind, crash.package, crash.process, crash.pid) == (
        CrashKind.JAVA,
        APP,
        APP.value,
        100,
    )
    assert crash.source is CrashSource.LOG_STREAM
    assert crash.error_type == NPE
    assert crash.occurred_at == datetime.fromtimestamp(START + 5.0, UTC)
    assert crash.stack is not None
    assert crash.stack.message == "boom"
    assert crash.stack.frames[0].owner == "com.example.app.Main"
    await rig.clock.advance(30)
    assert len(collector.crashes) == 1
    await watch.close()


async def test_the_events_come_in_the_order_the_crashes_settle(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.logs.push(*java_report(5.0, pid=1), *java_report(7.5, pid=2))
    rig.events.push(crash_record(5.0, pid=1), crash_record(7.5, pid=2))
    await rig.clock.advance(1.0)

    assert [c.pid for c in collector.crashes] == [1, 2]
    await watch.close()


async def test_a_record_without_a_report_becomes_a_stackless_system_event_after_the_grace(
    rig: Rig,
) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.events.push(crash_record(5.0, message="FLOOD-01"))
    await rig.clock.advance(1.9)
    assert collector.crashes == []
    await rig.clock.advance(0.3)

    [crash] = collector.crashes
    assert (crash.source, crash.stack, crash.error_type) == (CrashSource.SYSTEM_EVENT, None, NPE)
    assert "FLOOD-01" in crash.raw_report
    await watch.close()


async def test_a_report_without_a_record_is_a_log_stream_event_after_the_grace(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.logs.push(*java_report(5.0))
    await rig.clock.advance(2.2)
    assert collector.crashes == []
    await rig.clock.advance(1.0)

    [crash] = collector.crashes
    assert crash.source is CrashSource.LOG_STREAM
    await watch.close()


async def test_the_late_counterpart_of_a_crash_is_not_a_second_crash(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.events.push(crash_record(5.0))
    await rig.clock.advance(3.0)

    rig.logs.push(*java_report(5.2))
    await rig.clock.advance(5.0)

    assert len(collector.crashes) == 1
    await watch.close()


async def test_the_crashes_of_other_apps_are_ignored_and_a_secondary_process_is_not(
    rig: Rig,
) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.logs.push(*java_report(5.0, pid=1, process="com.other.app"))
    rig.events.push(crash_record(5.0, pid=1, process="com.other.app"))
    rig.logs.push(*java_report(9.0, pid=2, process=f"{APP.value}:sync"))
    rig.events.push(crash_record(9.0, pid=2, process=f"{APP.value}:sync"))
    await rig.clock.advance(5.0)

    assert [(c.process, c.pid) for c in collector.crashes] == [(f"{APP.value}:sync", 2)]
    await watch.close()


async def test_a_logged_exception_is_attributed_by_the_pid_of_its_process_start(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.logs.push(
        line(5.0, 321, "Dummy", "LOW-01: settings not loaded"),
        line(5.0, 321, "Dummy", "java.lang.IllegalStateException: LOW-01"),
        line(5.0, 321, "Dummy", "\tat com.example.app.App.load(App.java:3)"),
    )
    await rig.clock.advance(1.0)
    rig.events.push(process_start(4.9, 321, APP.value))
    await rig.clock.advance(1.0)

    [crash] = collector.crashes
    assert (crash.kind, crash.pid, crash.process) == (CrashKind.NON_FATAL, 321, APP.value)
    assert crash.source is CrashSource.LOG_STREAM
    await watch.close()


async def test_a_logged_exception_of_a_process_that_never_starts_is_dropped(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.logs.push(
        line(5.0, 321, "Dummy", "java.lang.IllegalStateException: x"),
        line(5.0, 321, "Dummy", "\tat a.B.c(B.java:3)"),
    )
    await rig.clock.advance(10.0)

    assert collector.crashes == []
    await watch.close()


async def test_what_happened_before_the_watch_was_opened_is_not_yielded(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.logs.push(*java_report(-30.0))
    rig.events.push(crash_record(-30.0))
    await rig.clock.advance(10.0)

    assert collector.crashes == []
    await watch.close()


async def test_a_secret_in_a_crash_is_masked_everywhere(rig: Rig) -> None:
    secrets = {Placeholder.PASSWORD: Secret("hunter2-pw")}
    watch = await rig.watch(secrets)
    collector = Collector(watch)

    rig.logs.push(*java_report(5.0, message="login with hunter2-pw failed"))
    rig.events.push(crash_record(5.0, message="login with hunter2-pw failed"))
    await rig.clock.advance(1.0)

    [crash] = collector.crashes
    assert crash.stack is not None
    assert crash.stack.message is not None
    assert "hunter2-pw" not in crash.stack.message + crash.raw_report
    assert Placeholder.PASSWORD.value in crash.stack.message
    await watch.close()


async def test_a_secret_in_a_record_alone_is_masked(rig: Rig) -> None:
    secrets = {Placeholder.PASSWORD: Secret("hunter2-pw")}
    watch = await rig.watch(secrets)
    collector = Collector(watch)

    rig.events.push(crash_record(5.0, message="login with hunter2-pw failed"))
    await rig.clock.advance(3.0)

    [crash] = collector.crashes
    assert "hunter2-pw" not in crash.raw_report
    assert Placeholder.PASSWORD.value in crash.raw_report
    await watch.close()


# --- closing ------------------------------------------------------------------------------


async def test_closing_gives_what_was_captured_and_ends_the_iteration(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.logs.push(*java_report(5.0))
    await let_tasks_run()

    await watch.close()
    await let_tasks_run()

    assert [c.pid for c in collector.crashes] == [100]
    assert collector.ended


async def test_closing_terminates_both_streams_and_leaves_no_task(rig: Rig) -> None:
    watch = await rig.watch()
    await let_tasks_run()
    others = asyncio.all_tasks() - {asyncio.current_task()}

    await watch.close()
    await let_tasks_run()

    assert len(others) == 3  # the two readers and the clock
    assert all(task.done() for task in others)
    assert asyncio.all_tasks() == {asyncio.current_task()}
    assert [o.stream.closed for o in rig.sources.opened] == [1, 1]


async def test_closing_twice_does_nothing_more(rig: Rig) -> None:
    watch = await rig.watch()

    await watch.close()
    await watch.close()

    assert [o.stream.closed for o in rig.sources.opened] == [1, 1]


async def test_closing_while_a_consumer_waits_ends_it(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    await let_tasks_run()
    assert not collector.ended

    await watch.close()
    await let_tasks_run()

    assert collector.ended


async def test_cancelling_the_consumer_leaves_the_watch_working(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    await let_tasks_run()
    collector.task.cancel()
    await let_tasks_run()

    rig.logs.push(*java_report(5.0))
    rig.events.push(crash_record(5.0))
    await rig.clock.advance(1.0)
    await watch.close()

    assert [c.pid async for c in _crashes(watch)] == [100]


async def _crashes(watch: CrashWatch) -> AsyncIterator[CrashEvent]:
    async for item in watch.events():
        if isinstance(item, CrashEvent):
            yield item


# --- restarts and gaps --------------------------------------------------------------------


async def test_a_stream_that_ends_is_started_again_from_its_last_line(rig: Rig) -> None:
    watch = await rig.watch()
    rig.events.push(line(4.0, 759, "am_kill", "[0,1,p,0,x,1]", "I"))
    await let_tasks_run()

    rig.events.end()
    await rig.clock.advance(0.5)

    assert [(o.buffers, o.since) for o in rig.sources.opened[2:]] == [("events", START + 4.0)]
    await watch.close()


async def test_a_replayed_crash_is_not_yielded_twice(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.logs.push(*java_report(5.0))
    rig.events.push(crash_record(5.0))
    await rig.clock.advance(1.0)

    rig.logs.end()
    rig.events.end()
    await rig.clock.advance(0.2)
    rig.logs.push(*java_report(5.0))  # the new stream replays from the last second
    rig.events.push(crash_record(5.0))
    await rig.clock.advance(10.0)

    assert len(collector.crashes) == 1
    await watch.close()


async def test_a_restart_that_replays_half_a_report_still_gets_it_whole(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    report = java_report(5.0)
    rig.logs.push(*report[:3])
    rig.events.push(crash_record(5.0))
    await let_tasks_run()

    rig.logs.end()
    await rig.clock.advance(0.2)
    rig.logs.push(*report)  # logcat starts again at the first line of the open report
    await rig.clock.advance(3.0)

    assert rig.sources.opened[2].since == START + 5.0
    [crash] = collector.crashes
    assert crash.stack is not None
    assert len(crash.stack.frames) == 2
    await watch.close()


async def test_a_gap_is_reported_once_with_what_the_restart_recovered(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.logs.push(line(10.0, 1, "x", "noise", "I"))
    rig.events.push(line(10.0, 1, "x", "noise", "I"))
    await let_tasks_run()
    await rig.clock.advance(1.0)

    rig.device_now(40.0)  # the moment at which the streams are back
    rig.logs.end()
    rig.events.end()
    await rig.clock.advance(0.3)
    rig.logs.push(*java_report(25.0))  # happened while nothing was reading
    rig.events.push(crash_record(25.0))
    await rig.clock.advance(1.0)
    assert collector.gaps == []
    await rig.clock.advance(5.0)

    [gap] = collector.gaps
    assert gap == CaptureGap(
        datetime.fromtimestamp(START + 10.0, UTC), datetime.fromtimestamp(START + 40.0, UTC), 1
    )
    assert [c.pid for c in collector.crashes] == [100]
    assert collector.items.index(gap) > collector.items.index(collector.crashes[0])
    await watch.close()


async def test_a_gap_that_recovered_nothing_says_so(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.device_now(12.0)
    rig.logs.end()
    await rig.clock.advance(0.2)

    await rig.clock.advance(6.0)

    [gap] = collector.gaps
    assert gap.reconciled == 0
    assert gap.end > gap.start
    await watch.close()


async def test_two_streams_that_drop_together_make_one_gap(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.logs.end()
    rig.events.end()
    await rig.clock.advance(0.2)

    await rig.clock.advance(6.0)

    assert len(collector.gaps) == 1
    await watch.close()


async def test_two_interruptions_apart_make_two_gaps(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.logs.end()
    await rig.clock.advance(10.0)
    rig.events.end()
    await rig.clock.advance(10.0)

    assert len(collector.gaps) == 2
    await watch.close()


async def test_a_restart_that_cannot_open_is_tried_again_after_one_second_then_two(
    rig: Rig,
) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.sources.refusals = 2
    rig.logs.push(line(1.0, 1, "x", "noise", "I"))
    await let_tasks_run()

    rig.logs.end()
    await rig.clock.advance(0.2)  # the first attempt, refused at once
    assert len(rig.sources.opened) == 2
    await rig.clock.advance(1.0)  # one second later: refused again
    assert len(rig.sources.opened) == 2
    await rig.clock.advance(2.0)  # two seconds later: it opens

    assert len(rig.sources.opened) == 3
    assert [s for s in rig.clock.slept if s in (1.0, 2.0)] == [1.0, 2.0]
    assert collector.error is None
    await watch.close()


async def test_three_restarts_that_fail_raise_device_unavailable_after_the_captured_crashes(
    rig: Rig,
) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.logs.push(*java_report(5.0))
    rig.events.push(crash_record(5.0))
    await rig.clock.advance(1.0)

    rig.sources.refusals = 99
    rig.logs.end()
    await rig.clock.advance(10.0)

    assert isinstance(collector.error, DeviceUnavailable)
    assert [c.pid for c in collector.crashes] == [100]
    assert [o.stream.closed for o in rig.sources.opened] == [1, 1]
    await watch.close()


async def test_a_stream_the_server_cannot_answer_for_is_never_started(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.sources.answers = False

    rig.logs.end()
    await rig.clock.advance(20.0)

    assert len(rig.sources.opened) == 2
    assert isinstance(collector.error, DeviceUnavailable)
    await watch.close()


async def test_a_stream_that_breaks_with_an_error_is_restarted_like_one_that_ends(
    rig: Rig,
) -> None:
    watch = await rig.watch()
    rig.logs.push(line(2.0, 1, "x", "noise", "I"))
    await let_tasks_run()

    rig.logs.break_with(CaptureFailed("the connection broke"))
    await rig.clock.advance(0.5)

    assert len(rig.sources.opened) == 3
    await watch.close()


async def test_a_restarted_stream_that_lives_is_not_a_failure(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    for _ in range(5):  # five drops of a stream that is quiet but healthy in between
        rig.events.end()
        await rig.clock.advance(7.0)

    assert collector.error is None
    assert len(rig.sources.streams(EVENT_BUFFERS)) == 6
    await watch.close()


async def test_a_gap_open_at_close_is_not_reported(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.logs.end()
    await rig.clock.advance(0.2)

    await watch.close()
    await rig.clock.advance(10.0)

    assert collector.gaps == []
    assert collector.ended
