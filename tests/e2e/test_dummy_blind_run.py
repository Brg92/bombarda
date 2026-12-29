# SPDX-License-Identifier: Apache-2.0
"""`bombarda run --blind` on the dummy app, on a real device: the exit of M3 (ADR-0061).

Opt-in: set `BOMBARDA_TEST_DEVICE` to the serial of a connected device or emulator
(CONTRIBUTING.md, section 7). Without it the module is skipped, as in CI.

It installs `fixtures/dummy-app/dist/dummy.apk`, clears its data before each run and uninstalls
it when the case ends. Nothing else on the device is changed.
"""

# ruff: noqa: E402 - nothing of the adapter is imported when there is no device to run on

import os

import pytest

SERIAL = os.environ.get("BOMBARDA_TEST_DEVICE", "")
if not SERIAL:
    pytest.skip("BOMBARDA_TEST_DEVICE names no device", allow_module_level=True)

import signal
import subprocess
import sys
import threading
import time
from collections.abc import Iterator, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

from bombarda.application.run_session import BlindSession, installed_app
from bombarda.application.session.parameters import SessionParameters
from bombarda.domain.command_result import CommandResult
from bombarda.domain.commands import ActionCommand, SendIntentCommand
from bombarda.domain.events import EndReason
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.intent import IntentSpec
from bombarda.domain.secret import Placeholder, Secret
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig
from bombarda.infrastructure.platforms import PlatformSettings
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from tests.e2e.delays import crash_delays, launch_blamed
from tests.e2e.device import clear_dummy, install_dummy, remove_dummy
from tests.e2e.oracle import PACKAGE, disagreements
from tests.e2e.order import distinct_in_order, first_difference
from tests.e2e.summary import parse_summary
from tests.fakes.embedded_adb import forbid_embedded_adb

SEED = 7
# Active minutes of the run that must find the catalog: about 10 of wall time, 3.5 times what the
# last entry needed when it was measured (ADR-0061).
MINUTES = 5
# Recovery does not count as active time until it equals it, and setup comes on top (ADR-0024).
RUN_TIMEOUT_SECONDS = 2 * MINUTES * 60 + 300
STOP_AFTER_SECONDS = 30
STOP_SECONDS = 8.0
# Long enough to compare: fewer distinct intents than this would prove little.
MINIMUM_ORDER = 10


@pytest.fixture
def isolated_user_configuration() -> None:
    """Keep the real home: an adb server started here needs the adb key that devices trust."""


@pytest.fixture
def dummy() -> Iterator[None]:
    remove_dummy(SERIAL)
    try:
        install_dummy(SERIAL)
        yield
    finally:
        remove_dummy(SERIAL)


def _command(minutes: int) -> list[str]:
    return [
        *(sys.executable, "-m", "bombarda", "run", "-d", SERIAL, "-p", PACKAGE, "--blind"),
        *("--seed", str(SEED), "--duration", str(minutes)),
    ]


def _environment(config_home: Path) -> dict[str, str]:
    """The environment of the developer, without their configuration of Bombarda."""
    environment = {k: v for k, v in os.environ.items() if k != "BOMBARDA_MODEL"}
    environment["XDG_CONFIG_HOME"] = str(config_home)
    environment["PYTHONIOENCODING"] = "utf-8"
    return environment


def test_a_blind_run_finds_each_catalog_entry_once(dummy: None, tmp_path: Path) -> None:
    result = subprocess.run(
        _command(MINUTES),
        capture_output=True,
        encoding="utf-8",
        env=_environment(tmp_path),
        timeout=RUN_TIMEOUT_SECONDS,
        check=False,
    )
    print(result.stdout)

    assert result.returncode == 1, result.stderr[-4000:]
    summary = parse_summary(result.stdout)
    assert summary.seed == SEED
    assert disagreements(summary.findings) == []


def test_ctrl_c_ends_a_run_at_once_with_its_summary(dummy: None, tmp_path: Path) -> None:
    errors = tmp_path / "stderr"
    with errors.open("w", encoding="utf-8") as stderr:
        process = subprocess.Popen(
            _command(MINUTES),
            stdout=subprocess.PIPE,
            stderr=stderr,
            encoding="utf-8",
            env=_environment(tmp_path),
        )
        watchdog = threading.Timer(180, process.kill)
        watchdog.start()
        try:
            assert process.stdout is not None
            for line in process.stdout:
                if line.startswith("Running a "):
                    break
            time.sleep(STOP_AFTER_SECONDS)
            assert process.poll() is None, errors.read_text(encoding="utf-8")[-4000:]

            stopped = time.monotonic()
            process.send_signal(signal.SIGINT)
            output, _ = process.communicate(timeout=60)
            taken = time.monotonic() - stopped
        finally:
            watchdog.cancel()
            if process.poll() is None:
                process.kill()
                process.wait()
    print(f"stopped in {taken:.1f} s")
    print(output)

    assert process.returncode == 128 + signal.SIGINT, errors.read_text(encoding="utf-8")[-4000:]
    assert taken < STOP_SECONDS
    assert "Session ended: interrupted" in output.split("\n")
    assert parse_summary(output).seed == SEED


class RecordingDriver(AndroidDriver):
    """The driver of the session, which notes every intent it is asked to send."""

    def __init__(self) -> None:
        super().__init__(AdbTransport())
        self.intents: list[IntentSpec] = []
        self.started: list[datetime] = []  # when each intent was asked for, in the same order

    async def execute(
        self,
        device: DeviceId,
        app: PackageName,
        command: ActionCommand,
        secrets: Mapping[Placeholder, Secret],
    ) -> CommandResult:
        if isinstance(command, SendIntentCommand):
            self.intents.append(command.intent)
            self.started.append(datetime.now(UTC))
        return await super().execute(device, app, command, secrets)


async def _session(seed: int) -> tuple[list[IntentSpec], list[tuple[str, ...]]]:
    """One minute of `light`: the distinct intents sent and the groups by first occurrence."""
    clear_dummy(SERIAL)
    factory = AndroidPlatformFactory(PlatformSettings())
    driver = RecordingDriver()
    device = DeviceId(SERIAL)
    info = next(found for found in await driver.list_devices() if found.id == device)
    session = BlindSession(
        config=SessionConfig(
            IntensityProfile.LIGHT, NavigationMode.BLIND, timedelta(minutes=1), Seed(seed)
        ),
        device=info,
        driver=driver,
        sentinel=factory.crash_sentinel(),
        prepare=installed_app(driver, factory.static_analyzer(), device, PackageName(PACKAGE)),
    )
    result = await session.run()
    # Printed before the assertion, so that a session that ends early is explained too.
    outcome = result.outcome
    sent = list(zip(driver.started, driver.intents, strict=True))
    interval = timedelta(seconds=SessionParameters().intent_interval)
    print(crash_delays(result.context.occurrences, sent, interval))
    print(
        f"clock offset {outcome.clock_offset.total_seconds():+.3f} s, "
        f"uncertainty {outcome.clock_uncertainty}; refused intents {outcome.refused_intents}"
    )
    for line in launch_blamed(result.context.occurrences, sent):
        print(line)
    assert outcome.reason is EndReason.TIMEOUT, outcome.error
    groups = sorted(
        result.context.crashes, key=lambda g: min(o.event.occurred_at for o in g.occurrences)
    )
    signatures = [(g.signature.error_type, *g.signature.frames) for g in groups]
    return distinct_in_order(driver.intents), signatures


@pytest.mark.asyncio
async def test_a_seed_gives_the_same_order_and_another_seed_another(
    dummy: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    forbid_embedded_adb(monkeypatch)

    first, first_groups = await _session(SEED)
    again, again_groups = await _session(SEED)
    other, _ = await _session(SEED + 1)

    common = min(len(first), len(again))
    print(f"distinct intents: {len(first)}, {len(again)}, {len(other)}")
    assert common >= MINIMUM_ORDER
    assert first_difference(first, again) is None
    assert first_difference(first, other) is not None
    if set(first_groups) == set(again_groups):
        assert first_groups == again_groups
