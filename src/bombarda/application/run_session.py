# SPDX-License-Identifier: Apache-2.0
"""One session from its device to its outcome: the target it prepares and what it returns.

The command line takes the device and builds the adapters; here is the order of the rest
(ADR-0058). Nothing is looked at before `BlindSession.run`.
"""

import uuid
from collections.abc import Mapping
from dataclasses import dataclass

from bombarda.application.map_target import map_installed_app
from bombarda.application.session.bus import session_event_bus
from bombarda.application.session.clock import Clock, SystemClock
from bombarda.application.session.orchestrator import PrepareTarget, SessionOrchestrator
from bombarda.application.session.outcome import SessionOutcome
from bombarda.application.session.parameters import SessionParameters
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.command_history import CommandRingBuffer
from bombarda.domain.device import DeviceInfo
from bombarda.domain.events import SessionEnded
from bombarda.domain.identity import DeviceId, PackageName, SessionId
from bombarda.domain.ports import CrashSentinel, DeviceDriver, StaticAnalyzer
from bombarda.domain.secret import Placeholder, Secret
from bombarda.domain.session_config import SessionConfig
from bombarda.domain.session_context import SessionContext


def installed_app(
    driver: DeviceDriver, analyzer: StaticAnalyzer, device: DeviceId, package: PackageName
) -> PrepareTarget:
    """Prepare an app that is on the device: pull its files and read them (ADR-0052)."""

    async def prepare() -> AppMetadata:
        return await map_installed_app(driver, analyzer, device, package)

    return prepare


def local_artifact(
    driver: DeviceDriver, analyzer: StaticAnalyzer, device: DeviceId, artifact: AppArtifact
) -> PrepareTarget:
    """Prepare an app from files on the host: install them, then map what was installed.

    What is read is what is on the device, and a `.apks` archive cannot be read on the host.
    """

    async def prepare() -> AppMetadata:
        package = await driver.install(device, artifact)
        return await map_installed_app(driver, analyzer, device, package)

    return prepare


@dataclass(frozen=True)
class SessionResult:
    """What a summary is made of."""

    context: SessionContext
    ended: SessionEnded
    outcome: SessionOutcome


class BlindSession:
    """A session of `--blind` that is ready to run, once."""

    def __init__(
        self,
        *,
        config: SessionConfig,
        device: DeviceInfo,
        driver: DeviceDriver,
        sentinel: CrashSentinel,
        prepare: PrepareTarget,
        secrets: Mapping[Placeholder, Secret] | None = None,
        clock: Clock | None = None,
        parameters: SessionParameters | None = None,
    ) -> None:
        secrets = {} if secrets is None else secrets
        self._context = SessionContext(
            id=SessionId(uuid.uuid4().hex),
            config=config,
            device=device,
            secrets=secrets,
            history=CommandRingBuffer.empty(config.history_size),
        )
        self._bus = session_event_bus(secrets)
        self._orchestrator = SessionOrchestrator(
            context=self._context,
            driver=driver,
            sentinel=sentinel,
            bus=self._bus,
            clock=SystemClock() if clock is None else clock,
            prepare=prepare,
            parameters=parameters,
        )

    def interrupt(self) -> None:
        """End the session as `INTERRUPTED`; a second call hurries its `TEARDOWN`."""
        self._orchestrator.interrupt()

    async def run(self) -> SessionResult:
        """Run to the end, with every event delivered. Raises as the orchestrator does."""
        ended: list[SessionEnded] = []

        async def note(event: SessionEnded) -> None:
            ended.append(event)

        self._bus.subscribe(SessionEnded, note)
        try:
            outcome = await self._orchestrator.run()
        finally:
            await self._bus.aclose()
        return SessionResult(self._context, ended[0], outcome)
