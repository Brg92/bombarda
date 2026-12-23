# SPDX-License-Identifier: Apache-2.0
"""The preparation of the target and the session built around it, over fakes (ADR-0058)."""

from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from bombarda.application.run_session import BlindSession, installed_app, local_artifact
from bombarda.application.session.orchestrator import PrepareTarget
from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.artifact import AppArtifact
from bombarda.domain.errors import InstallFailed
from bombarda.domain.events import EndReason
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import StaticAnalyzer
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig
from tests.fakes.clock import ManualClock
from tests.fakes.crash_sentinel import FakeCrashSentinel
from tests.fakes.device import FakeDevice, write_package
from tests.fakes.device_driver import FakeDeviceDriver
from tests.fakes.dummy_app import DUMMY_APP

pytestmark = pytest.mark.asyncio

PACKAGE = PackageName("com.example.app")
CONFIG = SessionConfig(IntensityProfile.LIGHT, NavigationMode.BLIND, timedelta(seconds=60), Seed(7))


class _Analyzer(StaticAnalyzer):
    """Knows the package of whatever it is given, and remembers it."""

    def __init__(self, package: PackageName = PACKAGE) -> None:
        self.analyzed: list[AppArtifact] = []
        self._package = package

    async def analyze(self, artifact: AppArtifact) -> AppMetadata:
        self.analyzed.append(artifact)
        return replace(DUMMY_APP, package=self._package, entry_points=())


def _session(device: FakeDevice, prepare: PrepareTarget) -> BlindSession:
    return BlindSession(
        config=CONFIG,
        device=device.info,
        driver=FakeDeviceDriver(device),
        sentinel=FakeCrashSentinel(device),
        prepare=prepare,
        clock=ManualClock(),
    )


async def test_an_installed_app_is_mapped() -> None:
    device, analyzer = FakeDevice(apps=[PACKAGE]), _Analyzer()

    metadata = await installed_app(FakeDeviceDriver(device), analyzer, device.info.id, PACKAGE)()

    assert metadata.package == PACKAGE
    assert len(analyzer.analyzed) == 1


async def test_a_local_artifact_is_installed_and_what_was_installed_is_mapped(
    tmp_path: Path,
) -> None:
    device, analyzer = FakeDevice(), _Analyzer()
    artifact = write_package(tmp_path / "app.apk", PACKAGE)

    metadata = await local_artifact(FakeDeviceDriver(device), analyzer, device.info.id, artifact)()

    assert metadata.package == PACKAGE
    assert PACKAGE in device.apps
    (pulled,) = analyzer.analyzed
    assert pulled.base != artifact.base


async def test_a_session_that_cannot_be_prepared_ends_with_an_error() -> None:
    device = FakeDevice()

    async def failing() -> AppMetadata:
        raise InstallFailed("no room")

    result = await _session(device, failing).run()

    assert result.outcome.reason is EndReason.ERROR
    assert result.outcome.error == "no room"
    assert result.ended.reason is EndReason.ERROR
    assert result.ended.session == result.context.id
    assert result.context.device == device.info
    assert result.context.secrets == {}


async def test_a_mismatch_between_the_package_and_its_files_is_an_error() -> None:
    device = FakeDevice(apps=[PACKAGE])
    analyzer = _Analyzer(PackageName("com.other.app"))
    prepare = installed_app(FakeDeviceDriver(device), analyzer, device.info.id, PACKAGE)

    result = await _session(device, prepare).run()

    assert result.outcome.reason is EndReason.ERROR
    assert "com.other.app" in str(result.outcome.error)


async def test_an_interrupt_before_the_run_ends_it_at_once() -> None:
    device = FakeDevice(apps=[PACKAGE])
    prepare = installed_app(
        FakeDeviceDriver(device), _Analyzer(), DeviceId(device.info.id.value), PACKAGE
    )
    session = _session(device, prepare)

    session.interrupt()
    result = await session.run()

    assert result.ended.reason is EndReason.INTERRUPTED
