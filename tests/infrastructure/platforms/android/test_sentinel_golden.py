# SPDX-License-Identifier: Apache-2.0
"""The whole watch fed with golden samples, as two live streams would feed it."""

from collections import Counter
from datetime import timedelta

import pytest

from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.infrastructure.platforms.android.crash_sources import EVENT_BUFFERS, LOG_BUFFERS
from bombarda.infrastructure.platforms.android.logcat_lines import parse_log_line
from bombarda.infrastructure.platforms.android.sentinel import AndroidCrashSentinel
from tests.fakes.clock import ManualClock
from tests.fakes.crash_sources import FakeCrashSources
from tests.infrastructure.platforms.android.logcat_samples import GOLDEN, REFERENCE

pytestmark = pytest.mark.asyncio

DUMMY = "dev.bombarda.dummy"


async def play(stream: str, events: str, package: str) -> list[CrashEvent]:
    """Everything the watch yields for the two samples, with time moving as the device's."""
    entries: list[tuple[float, int, str]] = []
    for order, relative in enumerate((stream, events)):
        for text in (GOLDEN / relative).read_text(encoding="utf-8", errors="replace").splitlines():
            if line := parse_log_line(text, REFERENCE):
                entries.append((line.time.timestamp(), order, text))
    entries.sort(key=lambda entry: entry[:2])
    clock = ManualClock()
    sources = FakeCrashSources(entries[0][0] - 1.0, REFERENCE.offset)
    watch = await AndroidCrashSentinel(sources, clock).open(
        DeviceId("emulator-5554"), PackageName(package), {}
    )
    logs, records = sources.latest(LOG_BUFFERS), sources.latest(EVENT_BUFFERS)
    moment = entries[0][0]
    for at, order, text in entries:
        await clock.advance(at - moment)
        moment = at
        (logs if order == 0 else records).push(text)
    await clock.advance(10.0)
    await watch.close()
    return [item async for item in watch.events() if isinstance(item, CrashEvent)]


@pytest.mark.parametrize("android", ["android16", "android10"])
async def test_the_dummy_java_crash_is_one_event_among_the_noise_of_the_app(android: str) -> None:
    events = await play(
        f"{android}/dummy-java-stream.log", f"{android}/dummy-java-events.log", DUMMY
    )

    assert [e.kind for e in events] == [CrashKind.NON_FATAL, CrashKind.STRICT_MODE, CrashKind.JAVA]
    crash = events[2]
    assert crash.source is CrashSource.LOG_STREAM
    assert crash.error_type == "java.lang.NullPointerException"
    assert crash.stack is not None
    assert crash.stack.cause is not None
    assert crash.occurred_at.utcoffset() == timedelta()
    assert len({e.id for e in events}) == 3


@pytest.mark.parametrize("android", ["android16", "android10"])
async def test_the_dummy_native_crash_is_one_event_with_the_signal(android: str) -> None:
    [crash] = await play(
        f"{android}/dummy-native-stream.log", f"{android}/dummy-native-events.log", DUMMY
    )

    assert (crash.kind, crash.error_type, crash.source) == (
        CrashKind.NATIVE,
        "SIGSEGV",
        CrashSource.LOG_STREAM,
    )
    assert crash.stack is not None
    assert len(crash.stack.frames) > 30


@pytest.mark.parametrize("android", ["android16", "android10"])
async def test_the_dummy_anr_is_one_event_with_the_category(android: str) -> None:
    [crash] = await play(
        f"{android}/dummy-anr-stream.log", f"{android}/dummy-anr-events.log", DUMMY
    )

    assert (crash.kind, crash.error_type) == (CrashKind.ANR, "Input dispatching timed out")


@pytest.mark.parametrize("android", ["android16", "android10"])
async def test_a_flood_that_lost_its_report_is_still_counted(android: str) -> None:
    [crash] = await play(
        f"{android}/dummy-flood-stream.log", f"{android}/dummy-flood-events.log", DUMMY
    )

    assert (crash.kind, crash.source, crash.stack) == (
        CrashKind.JAVA,
        CrashSource.SYSTEM_EVENT,
        None,
    )
    assert crash.raw_report.startswith("java.lang.IllegalStateException: FLOOD-01")


@pytest.mark.parametrize("android", ["android16", "android10"])
async def test_the_low_noise_of_the_dummy_app_has_two_events(android: str) -> None:
    events = await play(f"{android}/dummy-low-stream.log", f"{android}/dummy-low-events.log", DUMMY)

    assert [e.kind for e in events] == [CrashKind.NON_FATAL, CrashKind.STRICT_MODE]
    assert {e.process for e in events} == {DUMMY}


@pytest.mark.parametrize("android", ["android16", "android10"])
@pytest.mark.parametrize("name", ["java", "native", "anr", "flood", "low", "other-app"])
async def test_the_other_app_sees_nothing_of_the_dummy_app(android: str, name: str) -> None:
    assert (
        await play(
            f"{android}/dummy-{name}-stream.log",
            f"{android}/dummy-{name}-events.log",
            "dev.bombarda.testapp",
        )
        == []
    )


@pytest.mark.parametrize("android", ["android16", "android10"])
async def test_a_crash_of_another_app_is_seen_by_the_app_that_crashed(android: str) -> None:
    events = await play(
        f"{android}/dummy-other-app-stream.log", f"{android}/dummy-other-app-events.log", DUMMY
    )

    assert [e.kind for e in events] == [CrashKind.NON_FATAL, CrashKind.STRICT_MODE, CrashKind.JAVA]


@pytest.mark.parametrize("android", ["android16", "android10"])
async def test_sixty_five_crashes_of_a_run_are_sixty_five_events(android: str) -> None:
    events = await play(
        f"{android}/logcat-stream-50java-10native-5anr.log",
        f"{android}/logcat-events-50java-10native-5anr.log",
        "dev.bombarda.crashlab",
    )

    assert Counter(e.kind for e in events) == {
        CrashKind.JAVA: 50,
        CrashKind.NATIVE: 10,
        CrashKind.ANR: 5,
    }
    assert len({e.id for e in events}) == 65
    assert all(e.source is CrashSource.LOG_STREAM for e in events)
