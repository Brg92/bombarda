# SPDX-License-Identifier: Apache-2.0
"""The domain error hierarchy."""

import pytest

from bombarda.domain.errors import (
    AnalysisFailed,
    BombardaError,
    CaptureFailed,
    CommandFailed,
    DeviceUnavailable,
    InstallFailed,
    InvariantViolation,
    NavigationFailed,
    PortError,
    UnsupportedCommand,
)

PORT_ERRORS: list[type[PortError]] = [
    DeviceUnavailable,
    CommandFailed,
    UnsupportedCommand,
    AnalysisFailed,
    InstallFailed,
    CaptureFailed,
    NavigationFailed,
]


def test_invariant_violation_is_a_bombarda_error_and_a_value_error() -> None:
    assert issubclass(InvariantViolation, BombardaError)
    assert issubclass(InvariantViolation, ValueError)
    assert not issubclass(InvariantViolation, PortError)


@pytest.mark.parametrize("error", PORT_ERRORS)
def test_port_errors_are_caught_as_port_and_bombarda_errors(error: type[PortError]) -> None:
    assert issubclass(error, PortError)
    assert issubclass(error, BombardaError)
    assert not issubclass(error, ValueError)
