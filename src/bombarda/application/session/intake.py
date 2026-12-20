# SPDX-License-Identifier: Apache-2.0
"""What the machine takes from the crash feed, and how long it waits for it (ADR-0056)."""

from bombarda.application.session.clock import Clock
from bombarda.application.session.feed import CrashFeed, FeedEnded, FeedFailed, FeedItem
from bombarda.application.session.recorder import CrashRecorder, Recorded
from bombarda.application.session.waiting import wait_at_most
from bombarda.domain.crash import CaptureGap, CrashEvent
from bombarda.domain.errors import DeviceUnavailable


class CrashIntake:
    """Records every crash it takes, in every state (V-5), and gives them back.

    A lost capture raises `DeviceUnavailable` (T23), and so does a feed that ends while the watch
    is open. After `closing` the end of the feed is expected.
    """

    def __init__(self, feed: CrashFeed, recorder: CrashRecorder, clock: Clock) -> None:
        self._feed = feed
        self._recorder = recorder
        self._clock = clock
        self.closing = False
        self.ended = False

    def ready(self) -> list[Recorded]:
        """Record what is queued now."""
        return self._take(self._feed.ready())

    async def wait(self, seconds: float, *, stop_on_failure: bool) -> list[Recorded]:
        """Record what comes during `seconds`, or until a current failure with `stop_on_failure`."""
        deadline = self._clock.monotonic() + seconds
        taken: list[Recorded] = []
        while not self.ended:
            remaining = deadline - self._clock.monotonic()
            if remaining <= 0:
                break
            arrived, item = await wait_at_most(self._clock, remaining, self._feed.get())
            if not arrived or item is None:
                break
            recorded = self._take([item])
            taken += recorded
            if stop_on_failure and any(r.current for r in recorded):
                break
        return taken

    async def finish(self) -> None:
        """Record what the closed watch still yields, until its end."""
        while not self.ended:
            self._take([await self._feed.get()])

    def _take(self, items: list[FeedItem]) -> list[Recorded]:
        recorded: list[Recorded] = []
        for item in items:
            match item:
                case CrashEvent():
                    recorded.append(self._recorder.record(item))
                case CaptureGap():
                    self._recorder.record_gap(item)
                case FeedFailed(error=error):
                    self.ended = True
                    if not self.closing or isinstance(error, DeviceUnavailable):
                        raise error
                case FeedEnded():
                    self.ended = True
                    if not self.closing:
                        raise DeviceUnavailable("the crash capture ended before it was closed")
        return recorded
