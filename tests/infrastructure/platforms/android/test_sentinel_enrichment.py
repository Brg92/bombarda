# SPDX-License-Identifier: Apache-2.0
"""What the watch reads from dropbox and `exit-info`, and what it does when they say nothing."""

from datetime import UTC, datetime, timedelta

import pytest

from bombarda.domain.crash import CaptureGap, CrashKind, CrashSource
from bombarda.infrastructure.platforms.android.sentinel import DROPBOX_INTERVAL
from tests.fakes.clock import let_tasks_run
from tests.infrastructure.platforms.android.sentinel_rig import (
    APP,
    START,
    Collector,
    Rig,
    crash_record,
    line,
)

pytestmark = pytest.mark.asyncio

REASON = "Input dispatching timed out (a is not responding. Waited 5000ms)"


@pytest.fixture
def rig() -> Rig:
    return Rig()


def anr_report(at: float, pid: int = 100, process: str = APP.value) -> list[str]:
    return [
        line(at, 759, "ActivityManager", f"ANR in {process} ({process}/.Main)", tid=9),
        line(at, 759, "ActivityManager", f"PID: {pid}", tid=9),
        line(at, 759, "ActivityManager", f"Reason: {REASON}", tid=9),
    ]


def anr_record(at: float, pid: int = 100, process: str = APP.value) -> str:
    return line(at, 759, "am_anr", f"[0,{pid},{process},8,{REASON}]", "I")


def dropbox_entry(
    at: float, pid: int = 100, process: str = APP.value, offset: timedelta = timedelta()
) -> str:
    """An entry as the device prints it, in the time of its own zone."""
    local = (datetime.fromtimestamp(START + at, UTC) + offset).strftime("%Y-%m-%d %H:%M:%S")
    return "\n".join(
        [
            "Drop box contents: 1 entries",
            "",
            "========================================",
            f"{local} data_app_anr (compressed text, 100 bytes)",
            f"Process: {process}",
            f"PID: {pid}",
            "",
            f"----- pid {pid} at {local}+0100 -----",
            "DALVIK THREADS (2):",
            '"main" prio=5 tid=1 Sleeping',
            "  | group=main sCount=1",
            "  at java.lang.Thread.sleep(Native method)",
            "  at com.example.app.Main.hang(Main.java:20)",
            "",
            '"Binder:1" prio=5 tid=2 Native',
            "  at android.os.Binder.wait(Binder.java:1)",
            "",
        ]
    )


# --- ANR ----------------------------------------------------------------------------------


async def test_an_anr_gets_the_main_thread_that_dropbox_has(rig: Rig) -> None:
    rig.sources.dropbox = dropbox_entry(5.0)
    watch = await rig.watch()
    collector = Collector(watch)

    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await rig.clock.advance(1.5)

    [anr] = collector.crashes
    assert (anr.kind, anr.error_type, anr.source) == (
        CrashKind.ANR,
        "Input dispatching timed out",
        CrashSource.LOG_STREAM,
    )
    assert anr.stack is not None
    assert [(f.owner, f.symbol) for f in anr.stack.frames] == [
        ("java.lang.Thread", "sleep"),
        ("com.example.app.Main", "hang"),
    ]
    assert anr.stack.error_type == "Input dispatching timed out"
    assert len(rig.sources.dropbox_reads) == 1
    await watch.close()


async def test_the_dropbox_time_is_read_in_the_zone_of_the_device(rig: Rig) -> None:
    offset = timedelta(hours=5, minutes=30)
    rig.sources.offset = offset
    rig.sources.dropbox = dropbox_entry(5.0, offset=offset)
    watch = await rig.watch()
    collector = Collector(watch)

    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await rig.clock.advance(1.5)

    [anr] = collector.crashes
    assert anr.stack is not None
    await watch.close()


async def test_an_anr_waits_for_an_entry_that_comes_late_but_not_for_ever(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await rig.clock.advance(1.5)
    assert collector.crashes == []

    rig.sources.dropbox = dropbox_entry(5.0)
    await rig.clock.advance(DROPBOX_INTERVAL + 0.2)

    [anr] = collector.crashes
    assert anr.stack is not None
    assert len(rig.sources.dropbox_reads) == 2
    await watch.close()


async def test_an_anr_with_no_entry_in_five_seconds_is_yielded_with_no_stack(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)

    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await rig.clock.advance(8.0)

    [anr] = collector.crashes
    assert anr.stack is None
    assert anr.source is CrashSource.LOG_STREAM
    assert len(rig.sources.dropbox_reads) == 3
    await watch.close()


async def test_an_entry_of_another_process_pid_or_time_is_not_the_one(rig: Rig) -> None:
    rig.sources.dropbox = "\n".join(
        [
            dropbox_entry(5.0, pid=999),
            dropbox_entry(5.0, process="com.other"),
            dropbox_entry(500.0),
        ]
    )
    watch = await rig.watch()
    collector = Collector(watch)

    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await rig.clock.advance(8.0)

    [anr] = collector.crashes
    assert anr.stack is None
    await watch.close()


async def test_a_dropbox_that_cannot_be_read_costs_the_stack_and_not_the_crash(rig: Rig) -> None:
    rig.sources.fail_reads = True
    watch = await rig.watch()
    collector = Collector(watch)

    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await rig.clock.advance(2.0)

    [anr] = collector.crashes
    assert anr.stack is None
    assert len(rig.sources.dropbox_reads) == 1
    await watch.close()


async def test_an_anr_known_only_from_its_record_gets_the_stack_too(rig: Rig) -> None:
    rig.sources.dropbox = dropbox_entry(4.6)
    watch = await rig.watch()
    collector = Collector(watch)

    rig.events.push(anr_record(4.6))
    await rig.clock.advance(3.0)

    [anr] = collector.crashes
    assert (anr.source, anr.stack is not None) == (CrashSource.SYSTEM_EVENT, True)
    await watch.close()


async def test_closing_while_an_anr_waits_for_dropbox_yields_it_with_no_stack(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await rig.clock.advance(1.0)

    await watch.close()
    await let_tasks_run()

    [anr] = collector.crashes
    assert anr.stack is None
    assert collector.ended


async def test_closing_the_instant_an_anr_is_matched_does_not_lose_it(rig: Rig) -> None:
    watch = await rig.watch()
    collector = Collector(watch)
    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await let_tasks_run()
    await rig.clock.advance(0.55)  # the report is complete: the lookup is scheduled

    await watch.close()
    await let_tasks_run()

    assert len(collector.crashes) == 1


async def test_a_secret_in_the_stack_of_dropbox_is_masked(rig: Rig) -> None:
    from bombarda.domain.secret import Placeholder, Secret

    rig.sources.dropbox = dropbox_entry(5.0).replace("hang", "hunter2-pw")
    watch = await rig.watch({Placeholder.PASSWORD: Secret("hunter2-pw")})
    collector = Collector(watch)

    rig.events.push(anr_record(4.6))
    rig.logs.push(*anr_report(5.0))
    await rig.clock.advance(1.5)

    [anr] = collector.crashes
    assert anr.stack is not None
    assert all("hunter2-pw" not in (f.symbol or "") for f in anr.stack.frames)
    await watch.close()


# --- exit-info after a gap ----------------------------------------------------------------


def exit_entry(
    at: float,
    pid: int,
    reason: int,
    status: int = 0,
    description: str = "crash",
    process: str = APP.value,
) -> str:
    local = (datetime.fromtimestamp(START + at, UTC)).strftime("%Y-%m-%d %H:%M:%S.000")
    return (
        f"        ApplicationExitInfo #0:\n"
        f"          timestamp={local} pid={pid} realUid=1 packageUid=1 definingUid=1 user=0\n"
        f"          process={process} reason={reason} (X) subreason=0 (UNKNOWN) status={status}\n"
        f"          importance=100 pss=0.00 rss=0.00 description={description} "
        "state=empty trace=null\n"
    )


async def _gap_with(rig: Rig, exit_info: str | None) -> tuple[Collector, list[CaptureGap]]:
    rig.sources.exit_info = exit_info
    watch = await rig.watch()
    collector = Collector(watch)
    rig.device_now(60.0)
    rig.logs.end()
    rig.events.end()
    await rig.clock.advance(6.0)
    await watch.close()
    await let_tasks_run()
    return collector, collector.gaps


async def test_a_crash_that_only_exit_info_knows_is_counted_and_yielded(rig: Rig) -> None:
    collector, [gap] = await _gap_with(
        rig,
        exit_entry(20.0, 31, 4)
        + exit_entry(30.0, 32, 5, status=11)
        + exit_entry(
            40.0, 33, 6, description="user request after error: Broadcast of Intent { a }"
        ),
    )

    assert gap.reconciled == 3
    assert sorted(
        (c.kind.value, c.error_type, c.pid, c.source.value) for c in collector.crashes
    ) == [
        ("anr", "Broadcast of Intent", 33, "system_event"),
        ("java", "Unknown crash", 31, "system_event"),
        ("native", "SIGSEGV", 32, "system_event"),
    ]
    assert all(c.stack is None for c in collector.crashes)
    assert collector.items.index(gap) == len(collector.items) - 1


async def test_exit_info_adds_nothing_for_what_the_capture_already_saw(rig: Rig) -> None:
    rig.sources.exit_info = exit_entry(20.0, 100, 4)
    watch = await rig.watch()
    collector = Collector(watch)
    rig.events.push(crash_record(20.0))
    await rig.clock.advance(3.0)
    rig.device_now(60.0)
    rig.logs.end()
    rig.events.end()
    await rig.clock.advance(6.0)

    assert len(collector.crashes) == 1
    assert [g.reconciled for g in collector.gaps] == [0]  # seen live, so not recovered
    await watch.close()


@pytest.mark.parametrize(
    "entry",
    [
        exit_entry(20.0, 31, 10),  # a stop asked for by a command
        exit_entry(20.0, 31, 3),  # the system ran out of memory
        exit_entry(20.0, 31, 4, process="com.other"),
        exit_entry(500.0, 31, 4),  # after the gap
        exit_entry(-500.0, 31, 4),  # before it
    ],
)
async def test_exit_info_of_what_is_not_a_crash_of_the_app_in_the_gap_is_ignored(
    rig: Rig, entry: str
) -> None:
    collector, [gap] = await _gap_with(rig, entry)

    assert (gap.reconciled, collector.crashes) == (0, [])


async def test_a_device_with_no_exit_info_still_reports_its_gap(rig: Rig) -> None:
    collector, [gap] = await _gap_with(rig, None)

    assert (gap.reconciled, collector.crashes) == (0, [])


async def test_an_exit_info_that_cannot_be_read_still_reports_the_gap(rig: Rig) -> None:
    rig.sources.fail_reads = True

    _, [gap] = await _gap_with(rig, None)

    assert gap.reconciled == 0
