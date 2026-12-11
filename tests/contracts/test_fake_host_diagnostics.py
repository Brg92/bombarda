# SPDX-License-Identifier: Apache-2.0
"""The fake host honors the contract of `HostDiagnostics`."""

import pytest

from bombarda.domain.ports import HostDiagnostics
from tests.contracts.host_diagnostics import HostDiagnosticsContract
from tests.fakes.diagnostics import FakeHostDiagnostics


class TestFakeHostDiagnostics(HostDiagnosticsContract):
    @pytest.fixture
    def diagnostics(self) -> HostDiagnostics:
        return FakeHostDiagnostics()

    @pytest.fixture
    def ready_serial(self) -> str:
        return "SERIAL1"
