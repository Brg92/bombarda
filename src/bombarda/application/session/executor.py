# SPDX-License-Identifier: Apache-2.0
"""The one place that runs commands: it stamps, records and announces each one (ADR-0056)."""

from dataclasses import dataclass

from bombarda.application.event_bus import DomainEventBus
from bombarda.application.session.clock import Clock
from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.command_result import CommandResult, CommandStatus
from bombarda.domain.commands import ActionCommand
from bombarda.domain.errors import CommandFailed
from bombarda.domain.events import CommandExecuted
from bombarda.domain.identity import PackageName
from bombarda.domain.ports import DeviceDriver
from bombarda.domain.secret import mask_secrets
from bombarda.domain.session_context import SessionContext
from bombarda.domain.text import one_line


@dataclass(frozen=True)
class Executed:
    """A command that ran. `raised` says that the driver raised `CommandFailed` for it."""

    entry: ExecutedCommand
    raised: bool

    @property
    def failed(self) -> bool:
        return self.entry.result.status is CommandStatus.FAILED


class CommandExecutor:
    """Runs one command at a time and appends it to the history of the context.

    `DeviceUnavailable` and `UnsupportedCommand` are not caught: the machine decides what they
    mean. A command that was cancelled leaves no entry.
    """

    def __init__(
        self,
        driver: DeviceDriver,
        context: SessionContext,
        app: PackageName,
        bus: DomainEventBus,
        clock: Clock,
    ) -> None:
        self._driver = driver
        self._context = context
        self._app = app
        self._bus = bus
        self._clock = clock
        self._sequence = 0

    async def run(self, command: ActionCommand) -> Executed:
        started = self._clock.utc_now()
        raised = False
        try:
            result = await self._driver.execute(
                self._context.device.id, self._app, command, self._context.secrets
            )
        except CommandFailed as error:
            raised = True
            detail = mask_secrets(one_line(str(error)), self._context.secrets)
            result = CommandResult(CommandStatus.FAILED, detail)
        finished = max(started, self._clock.utc_now())
        entry = ExecutedCommand(self._sequence, command, started, finished, result)
        self._sequence += 1
        self._context.history = self._context.history.append(entry)
        self._bus.publish(CommandExecuted(self._context.id, finished, entry))
        return Executed(entry, raised)
