# SPDX-License-Identifier: Apache-2.0
"""What the fake sentinel can do beyond the contract, for application tests (state machine §7.2)."""

from datetime import UTC, datetime, timedelta

import pytest

from bombarda.domain.crash import CrashEvent, CrashKind
from bombarda.domain.identity import PackageName
from bombarda.domain.ports import CrashWatch
from tests.fakes.crash_sentinel import FakeCrashSentinel
from tests.fakes.device import FakeDevice, ProcessState

APP = PackageName("com.example.app")
NOW = datetime(2026, 1, 1, 12, tzinfo=UTC)

pytestmark = pytest.mark.asyncio


async def drain(watch: CrashWatch) -> list[CrashEvent]:
    await watch.close()
    return [event async for event in watch.events() if isinstance(event, CrashEvent)]


async def test_reports_late_and_out_of_order_with_the_chosen_times() -> None:
    fake = FakeDevice(apps=[APP])
    fake.launch(APP)
    watch = await FakeCrashSentinel(fake).open(fake.info.id, APP, {})
    earlier = NOW - timedelta(seconds=30)

    fake.report(APP, occurred_at=NOW)
    fake.report(APP, occurred_at=earlier)

    assert [crash.occurred_at for crash in await drain(watch)] == [NOW, earlier]
    assert fake.state(APP) is ProcessState.RUNNING


@pytest.mark.parametrize("kind", [CrashKind.NON_FATAL, CrashKind.STRICT_MODE])
async def test_what_is_not_a_failure_leaves_the_process_running(kind: CrashKind) -> None:
    fake = FakeDevice(apps=[APP])
    fake.launch(APP)
    watch = await FakeCrashSentinel(fake).open(fake.info.id, APP, {})

    fake.crash(APP, kind=kind)

    assert [crash.kind for crash in await drain(watch)] == [kind]
    assert fake.state(APP) is ProcessState.RUNNING


async def test_yields_only_the_crashes_of_the_watched_app() -> None:
    other = PackageName("com.example.other")
    fake = FakeDevice(apps=[APP, other])
    watch = await FakeCrashSentinel(fake).open(fake.info.id, APP, {})

    fake.crash(other)
    fake.crash(APP)

    assert [crash.package for crash in await drain(watch)] == [APP]
