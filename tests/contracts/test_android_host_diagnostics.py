# SPDX-License-Identifier: Apache-2.0
"""The Android adapter honors the contract of `HostDiagnostics`.

Over fake programs and processes it always runs. On the real host it is opt-in, like the
`DeviceDriver` contract: set `BOMBARDA_TEST_DEVICE` to the serial of a ready device
(CONTRIBUTING.md, section 7). It only reads.
"""

import os

import pytest

from bombarda.domain.ports import HostDiagnostics
from bombarda.infrastructure.platforms.android.diagnostics import AndroidDiagnostics
from bombarda.infrastructure.platforms.android.factory import AndroidPlatformFactory
from tests.contracts.host_diagnostics import HostDiagnosticsContract
from tests.fakes.adb_transport import FakeAdbDevice, FakeAdbTransport
from tests.fakes.embedded_adb import forbid_embedded_adb
from tests.fakes.host_tools import SDK, FakeMachine, FakeTools

_SERIAL = os.environ.get("BOMBARDA_TEST_DEVICE", "")


class TestAndroidHostDiagnostics(HostDiagnosticsContract):
    @pytest.fixture
    def diagnostics(self) -> HostDiagnostics:
        adb = FakeAdbTransport(FakeAdbDevice("SERIAL1"))
        return AndroidDiagnostics(FakeTools(), FakeMachine(), lambda: adb, {"ANDROID_HOME": SDK})

    @pytest.fixture
    def ready_serial(self) -> str:
        return "SERIAL1"


@pytest.mark.skipif(not _SERIAL, reason="BOMBARDA_TEST_DEVICE names no device")
class TestAndroidHostDiagnosticsOnThisHost(HostDiagnosticsContract):
    @pytest.fixture
    def diagnostics(self, monkeypatch: pytest.MonkeyPatch) -> HostDiagnostics:
        forbid_embedded_adb(monkeypatch)
        return AndroidPlatformFactory().host_diagnostics()

    @pytest.fixture
    def ready_serial(self) -> str:
        return _SERIAL
