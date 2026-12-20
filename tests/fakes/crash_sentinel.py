# SPDX-License-Identifier: Apache-2.0
"""A `CrashSentinel` over fake devices."""

import asyncio
from collections.abc import AsyncIterator, Mapping
from dataclasses import replace

from bombarda.domain.crash import CaptureGap, CrashEvent
from bombarda.domain.errors import DeviceUnavailable
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import CrashSentinel, CrashWatch
from bombarda.domain.secret import Placeholder, Secret, mask_secrets
from tests.fakes.device import FakeDevice, find_device


class FakeCrashWatch(CrashWatch):
    """Listens to a device, merges the reports of one crash and masks the secrets."""

    def __init__(
        self, device: FakeDevice, app: PackageName, secrets: Mapping[Placeholder, Secret]
    ) -> None:
        self._secrets = dict(secrets)
        self._seen: set[str] = set()
        # A crash, the loss of the capture, or `None` once the watch is closed.
        self._queue: asyncio.Queue[CrashEvent | CaptureGap | DeviceUnavailable | None] = (
            asyncio.Queue()
        )
        self._closed = False
        self._device = device
        self._registration = (app, self)
        device.listeners.append(self._registration)

    def receive(self, report: CrashEvent) -> None:
        # The first report wins: the log stream comes first and has the evidence.
        if report.id not in self._seen:
            self._seen.add(report.id)
            self._queue.put_nowait(self._mask(report))

    def report_gap(self, gap: CaptureGap) -> None:
        self._queue.put_nowait(gap)

    def lose(self) -> None:
        self._queue.put_nowait(DeviceUnavailable("the capture is lost"))

    def events(self) -> AsyncIterator[CrashEvent | CaptureGap]:
        return self._iterate()

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self._registration in self._device.listeners:
            self._device.listeners.remove(self._registration)
        self._queue.put_nowait(None)

    async def _iterate(self) -> AsyncIterator[CrashEvent | CaptureGap]:
        while (item := await self._queue.get()) is not None:
            if isinstance(item, DeviceUnavailable):
                raise item
            yield item
        # Left in place, so that any other iteration ends too.
        self._queue.put_nowait(None)

    def _mask(self, event: CrashEvent) -> CrashEvent:
        stack = event.stack
        if stack is not None and stack.message is not None:
            stack = replace(stack, message=mask_secrets(stack.message, self._secrets))
        return replace(event, stack=stack, raw_report=mask_secrets(event.raw_report, self._secrets))


class FakeCrashSentinel(CrashSentinel):
    def __init__(self, *devices: FakeDevice) -> None:
        self._devices = devices

    async def open(
        self, device: DeviceId, app: PackageName, secrets: Mapping[Placeholder, Secret]
    ) -> CrashWatch:
        return FakeCrashWatch(find_device(self._devices, device), app, secrets)
