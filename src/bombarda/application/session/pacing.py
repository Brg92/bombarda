# SPDX-License-Identifier: Apache-2.0
"""How far apart Intents start, so that a crash can be told from its neighbours (ADR-0062)."""

from bombarda.domain.commands import ActionCommand, SendIntentCommand
from bombarda.domain.intent import ComponentName

# Below this a pause is the rounding of the clock, not a wait.
_NEGLIGIBLE = 1e-6


class Pacer:
    """Keeps two Intents to one component `interval` seconds apart, start to start.

    A `paced` Intent is kept apart from the one before it whatever its component, and so is
    the Intent that follows it.
    """

    def __init__(self, interval: float) -> None:
        self._interval = interval
        self._by_component: dict[ComponentName, float] = {}
        self._last: float | None = None
        self._last_paced = False

    def pause(self, command: ActionCommand, now: float, *, paced: bool) -> float:
        """How long to wait from `now` before `command` may start."""
        if not isinstance(command, SendIntentCommand):
            return 0.0
        starts = [now]
        component = command.intent.component
        if component is not None and component in self._by_component:
            starts.append(self._by_component[component] + self._interval)
        if (paced or self._last_paced) and self._last is not None:
            starts.append(self._last + self._interval)
        pause = max(starts) - now
        return pause if pause > _NEGLIGIBLE else 0.0

    def sent(self, command: ActionCommand, now: float, *, paced: bool) -> None:
        if not isinstance(command, SendIntentCommand):
            return
        if command.intent.component is not None:
            self._by_component[command.intent.component] = now
        self._last = now
        self._last_paced = paced
