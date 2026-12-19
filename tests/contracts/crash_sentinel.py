# SPDX-License-Identifier: Apache-2.0
"""The contract of `CrashSentinel` and of the `CrashWatch` it opens (domain model §5.1).

Nothing here waits for a fixed time: a platform says how long a crash may take to arrive
(`timeout`) and when all its data sources have had time to report (`settle`).
"""

import asyncio
from abc import ABC, abstractmethod
from collections.abc import AsyncIterator, Iterable, Iterator, Mapping
from dataclasses import fields, is_dataclass
from pathlib import Path
from typing import cast

import pytest

from bombarda.domain.command_result import CommandStatus
from bombarda.domain.commands import (
    ActionCommand,
    ClearAppDataCommand,
    KillProcessCommand,
    LaunchAppCommand,
    RevokePermissionCommand,
    StopAppCommand,
)
from bombarda.domain.crash import CaptureGap, CrashEvent, CrashKind
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import CrashSentinel, CrashWatch, DeviceDriver
from bombarda.domain.secret import Placeholder, Secret

SECRETS = {
    Placeholder.USERNAME: Secret("alice-4821"),
    Placeholder.PASSWORD: Secret("s3cret-hunter2"),
}
ABSENT = DeviceId("absent-device")


class CrashSentinelHarness(ABC):
    """A sentinel, and a driver for the same device, on which `app` is installed."""

    sentinel: CrashSentinel
    driver: DeviceDriver
    device: DeviceId
    app: PackageName
    permission: str  # a permission `app` holds and that can be revoked
    timeout: float = 5.0  # seconds a crash may take to be yielded
    # Kinds that the app under test produces on its own at every start. A real app logs
    # exceptions and StrictMode violations as it launches (ADR-0046); the contract is about
    # crashes, so its helpers leave these kinds out. A fake app has none.
    background_kinds: frozenset[CrashKind] = frozenset()

    @abstractmethod
    async def crash(self, message: str) -> None:
        """Make the running app die of a fatal Java exception that carries `message`.

        Every data source of the platform reports it.
        """

    @abstractmethod
    async def settle(self) -> None:
        """Return once every data source has had time to report what happened so far."""

    @abstractmethod
    async def lose_capture(self) -> None:
        """Cut the capture so that it cannot be resumed."""


@pytest.mark.asyncio
class CrashSentinelContract(ABC):
    @pytest.fixture
    @abstractmethod
    def harness(self, tmp_path: Path) -> CrashSentinelHarness: ...

    async def test_the_events_are_an_asynchronous_iterator(
        self, harness: CrashSentinelHarness
    ) -> None:
        watch = await _open(harness)

        assert isinstance(watch.events(), AsyncIterator)

        await watch.close()

    async def test_yields_a_crash_once_even_if_several_sources_report_it(
        self, harness: CrashSentinelHarness
    ) -> None:
        watch = await _open(harness)
        events = watch.events()
        await _relaunch(harness)

        await harness.crash("boom")

        [crash] = await _close_and_drain(harness, watch, events)
        assert crash.package == harness.app
        assert crash.kind is CrashKind.JAVA

    async def test_keeps_yielding_after_the_app_restarts(
        self, harness: CrashSentinelHarness
    ) -> None:
        watch = await _open(harness)
        events = watch.events()
        await _relaunch(harness)
        await harness.crash("first")
        first = await _next(harness, events)

        await _relaunch(harness)
        await harness.crash("second")
        second = await _next(harness, events)

        assert first.id != second.id
        assert await _close_and_drain(harness, watch, events) == []

    @pytest.mark.parametrize(
        "command_type", [StopAppCommand, KillProcessCommand, ClearAppDataCommand]
    )
    async def test_yields_nothing_when_a_command_ends_the_process(
        self, harness: CrashSentinelHarness, command_type: type[ActionCommand]
    ) -> None:
        watch = await _open(harness)
        events = watch.events()
        await _relaunch(harness)

        await _execute(harness, command_type())

        assert await _close_and_drain(harness, watch, events) == []

    async def test_yields_nothing_when_a_permission_is_revoked(
        self, harness: CrashSentinelHarness
    ) -> None:
        watch = await _open(harness)
        events = watch.events()
        await _relaunch(harness)

        await _execute(harness, RevokePermissionCommand(harness.permission))

        assert await _close_and_drain(harness, watch, events) == []

    async def test_yields_nothing_that_happened_before_it_was_opened(
        self, harness: CrashSentinelHarness
    ) -> None:
        await _relaunch(harness)
        await harness.crash("earlier")
        await harness.settle()

        watch = await _open(harness)
        events = watch.events()
        await _relaunch(harness)
        await harness.crash("later")

        [crash] = await _close_and_drain(harness, watch, events)
        assert any("later" in text for text in _texts(crash))

    async def test_closing_ends_a_waiting_iteration(self, harness: CrashSentinelHarness) -> None:
        watch = await _open(harness)
        waiting = asyncio.create_task(_collect(harness, watch.events()))
        await asyncio.sleep(0)  # let it start waiting
        assert not waiting.done()

        await watch.close()

        async with asyncio.timeout(harness.timeout):
            assert await waiting == []

    async def test_closing_twice_is_safe(self, harness: CrashSentinelHarness) -> None:
        watch = await _open(harness)
        events = watch.events()

        await watch.close()
        await watch.close()

        assert await _collect(harness, events) == []

    async def test_closing_a_watch_leaves_the_others_open(
        self, harness: CrashSentinelHarness
    ) -> None:
        closed = await _open(harness)
        watch = await _open(harness)
        events = watch.events()
        await closed.close()
        await _relaunch(harness)

        await harness.crash("boom")

        assert len(await _close_and_drain(harness, watch, events)) == 1

    async def test_no_event_holds_a_secret(self, harness: CrashSentinelHarness) -> None:
        watch = await _open(harness, SECRETS)
        events = watch.events()
        await _relaunch(harness)
        username, password = (secret.reveal() for secret in SECRETS.values())

        await harness.crash(f"login of {username} with {password} failed")

        [crash] = await _close_and_drain(harness, watch, events)
        texts = list(_texts(crash))
        for placeholder, secret in SECRETS.items():
            assert not any(secret.reveal() in text for text in texts)
            # The message was captured and masked, not just left out.
            assert any(placeholder.value in text for text in texts)

    async def test_raises_if_the_capture_is_lost(self, harness: CrashSentinelHarness) -> None:
        watch = await _open(harness)
        events = watch.events()

        await harness.lose_capture()

        with pytest.raises(DeviceUnavailable):
            await _next(harness, events)
        await watch.close()

    async def test_cannot_open_on_an_unreachable_device(
        self, harness: CrashSentinelHarness
    ) -> None:
        with pytest.raises(DeviceUnavailable):
            await harness.sentinel.open(ABSENT, harness.app, {})


async def _open(
    harness: CrashSentinelHarness, secrets: Mapping[Placeholder, Secret] | None = None
) -> CrashWatch:
    return await harness.sentinel.open(harness.device, harness.app, secrets or {})


async def _execute(harness: CrashSentinelHarness, command: ActionCommand) -> None:
    result = await harness.driver.execute(harness.device, harness.app, command, {})
    assert result.status is CommandStatus.DONE


async def _relaunch(harness: CrashSentinelHarness) -> None:
    """Start the app as the application does (state machine §2.2)."""
    await _execute(harness, StopAppCommand())
    await _execute(harness, LaunchAppCommand())


def _counts(harness: CrashSentinelHarness, event: CrashEvent | CaptureGap) -> bool:
    """Whether the contract looks at this item: a crash, and not a gap or background noise."""
    return isinstance(event, CrashEvent) and event.kind not in harness.background_kinds


async def _next(
    harness: CrashSentinelHarness, events: AsyncIterator[CrashEvent | CaptureGap]
) -> CrashEvent:
    """The next crash; a gap is not one, and the contract is about crashes."""
    async with asyncio.timeout(harness.timeout):
        while True:
            event = await anext(events)
            if isinstance(event, CrashEvent) and _counts(harness, event):
                return event


async def _collect(
    harness: CrashSentinelHarness, events: AsyncIterator[CrashEvent | CaptureGap]
) -> list[CrashEvent]:
    return [e async for e in events if isinstance(e, CrashEvent) and _counts(harness, e)]


async def _close_and_drain(
    harness: CrashSentinelHarness,
    watch: CrashWatch,
    events: AsyncIterator[CrashEvent | CaptureGap],
) -> list[CrashEvent]:
    """Close the watch and return what it had captured and not yet yielded."""
    await harness.settle()
    await watch.close()
    async with asyncio.timeout(harness.timeout):
        return await _collect(harness, events)


def _texts(value: object) -> Iterator[str]:
    """Every string held anywhere in `value`."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, tuple):
        for item in cast("Iterable[object]", value):
            yield from _texts(item)
    elif is_dataclass(value):
        for field in fields(value):
            yield from _texts(getattr(value, field.name))
