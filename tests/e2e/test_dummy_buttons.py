# SPDX-License-Identifier: Apache-2.0
"""The sentinel detects the three crashes of the dummy app that only a button raises (ADR-0061).

Opt-in: set `BOMBARDA_TEST_DEVICE` to the serial of a connected device or emulator
(CONTRIBUTING.md, section 7). Without it the module is skipped, as in CI.

It installs the dummy app, taps one button in each case and uninstalls the app. The dump of the
screen it writes on the device is removed. Nothing else is changed.
"""

# ruff: noqa: E402 - nothing of the adapter is imported when there is no device to run on

import os

import pytest

SERIAL = os.environ.get("BOMBARDA_TEST_DEVICE", "")
if not SERIAL:
    pytest.skip("BOMBARDA_TEST_DEVICE names no device", allow_module_level=True)

import asyncio
import contextlib
import time
from collections.abc import Iterator

from bombarda.domain.command_result import CommandStatus
from bombarda.domain.commands import LaunchAppCommand
from bombarda.domain.crash import CrashEvent
from bombarda.domain.crash_group import CrashOccurrence, group_crashes
from bombarda.domain.crash_signature import signature_of
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.ports import CrashWatch
from bombarda.infrastructure.platforms import PlatformSettings
from bombarda.infrastructure.platforms.android.driver import AndroidDriver
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory
from bombarda.infrastructure.platforms.android.transport.adb import AdbTransport
from tests.domain.test_crash_group import NO_FACTS
from tests.e2e.device import adb, install_dummy, remove_dummy
from tests.e2e.oracle import BUTTON_ENTRIES, PACKAGE
from tests.e2e.screen import centre_of
from tests.fakes.dummy_app import DUMMY_APP
from tests.fakes.embedded_adb import forbid_embedded_adb

LAUNCH_SECONDS = 5.0
DETECTION_SECONDS = 40.0
# What could report the same failure a second time has arrived by then.
SETTLE_SECONDS = 5.0
DUMP = "/sdcard/bombarda-window.xml"
# Two events at once: on Android 10 `input` waits for the app, and one after the other never
# leaves an event waiting behind another (ADR-0046).
ANR_KEYS = "input keyevent KEYCODE_BACK & sleep 1; input keyevent KEYCODE_BACK &"


@pytest.fixture
def isolated_user_configuration() -> None:
    """Keep the real home: an adb server started here needs the adb key that devices trust."""


@pytest.fixture
def dummy() -> Iterator[None]:
    remove_dummy(SERIAL)
    try:
        install_dummy(SERIAL)
        # A crash dialog of an earlier run would cover the buttons; newer versions refuse this.
        adb(SERIAL, "shell", "am", "broadcast", "-a", "android.intent.action.CLOSE_SYSTEM_DIALOGS")
        yield
    finally:
        remove_dummy(SERIAL)


def _button(resource_id: str) -> tuple[int, int]:
    try:
        dumped = adb(SERIAL, "shell", "uiautomator", "dump", DUMP)
        assert dumped.returncode == 0, dumped.stderr
        return centre_of(adb(SERIAL, "exec-out", "cat", DUMP).stdout, resource_id)
    finally:
        adb(SERIAL, "shell", "rm", "-f", DUMP)


async def _collect(
    watch: CrashWatch, events: list[tuple[float, CrashEvent]], failed: asyncio.Event
) -> None:
    async for item in watch.events():
        if isinstance(item, CrashEvent):
            events.append((time.monotonic(), item))
            if item.kind.is_failure:
                failed.set()


@pytest.mark.asyncio
@pytest.mark.parametrize("button", list(BUTTON_ENTRIES))
async def test_a_button_crash_is_one_failure_and_one_group(
    button: str, dummy: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    forbid_embedded_adb(monkeypatch)
    driver = AndroidDriver(AdbTransport())
    device, app = DeviceId(SERIAL), PackageName(PACKAGE)
    sentinel = AndroidPlatformFactory(PlatformSettings()).crash_sentinel()
    events: list[tuple[float, CrashEvent]] = []

    failed = asyncio.Event()

    watch = await sentinel.open(device, app, {})
    reader = asyncio.create_task(_collect(watch, events, failed))
    try:
        launched = await driver.execute(device, app, LaunchAppCommand(), {})
        assert launched.status is CommandStatus.DONE, launched.detail
        await asyncio.sleep(LAUNCH_SECONDS)
        x, y = await asyncio.to_thread(_button, button)

        tapped = time.monotonic()
        await asyncio.to_thread(adb, SERIAL, "shell", "input", "tap", str(x), str(y))
        if button == "anr_01":
            await asyncio.to_thread(adb, SERIAL, "shell", ANR_KEYS)

        with contextlib.suppress(TimeoutError):
            async with asyncio.timeout(DETECTION_SECONDS):
                await failed.wait()
        await asyncio.sleep(SETTLE_SECONDS)
    finally:
        await watch.close()
        await reader

    for received, event in events:
        print(f"{event.kind.value} {event.error_type}: {received - tapped:.1f} s after the tap")
    failures = [event for _, event in events if event.kind.is_failure]
    assert [(event.kind, event.error_type) for event in failures] == [BUTTON_ENTRIES[button]]
    occurrences = [
        CrashOccurrence(
            event,
            signature_of(event, DUMMY_APP.namespaces, DUMMY_APP.native_libraries),
            NO_FACTS,
            (),
            False,
        )
        for _, event in events
    ]
    groups = group_crashes(occurrences)
    assert len([g for g in groups if g.signature.kind.is_failure]) == 1
