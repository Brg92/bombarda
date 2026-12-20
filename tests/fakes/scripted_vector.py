# SPDX-License-Identifier: Apache-2.0
"""A finite vector for tests: its script says, step by step, an Intent or a restart."""

from bombarda.application.session.vectors import Step, VectorCoverage
from bombarda.domain.commands import SendIntentCommand
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentKind, ComponentName, IntentSpec

# What a scripted vector gives instead of a command.
RESTART = "restart"
INTENT = "intent"
SERVICE = "service"  # an Intent that starts a service

_INTENT = SendIntentCommand(IntentSpec(action="android.intent.action.VIEW"))
_SERVICE = SendIntentCommand(
    IntentSpec(
        component=ComponentName(
            PackageName("dev.bombarda.dummy"), "dev.bombarda.dummy.Sync", ComponentKind.SERVICE
        )
    )
)


class ScriptedVector:
    """A finite vector: its script says, step by step, an Intent or a request to restart."""

    name = "scripted"

    def __init__(self, script: list[str]) -> None:
        self._script = script
        self._position = 0
        self.rewound: list[int] = []

    def next(self) -> Step | None:
        if self._position >= len(self._script):
            return None
        position = self._position
        self._position += 1
        if self._script[position] == RESTART:
            return Step(position, None)
        if self._script[position] == SERVICE:
            return Step(position, _SERVICE)
        return Step(position, _INTENT)

    def rewind(self, position: int) -> None:
        self.rewound.append(position)
        self._position = position

    def coverage(self) -> VectorCoverage:
        return VectorCoverage(self.name, self._position, len(self._script), False)
