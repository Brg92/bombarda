# SPDX-License-Identifier: Apache-2.0
"""CrashKind and Severity."""

import pytest

from bombarda.domain.crash import CrashKind, Severity


@pytest.mark.parametrize(
    ("kind", "is_failure"),
    [
        (CrashKind.JAVA, True),
        (CrashKind.NATIVE, True),
        (CrashKind.ANR, True),
        (CrashKind.NON_FATAL, False),
        (CrashKind.STRICT_MODE, False),
    ],
)
def test_only_crashes_and_anrs_are_failures(kind: CrashKind, is_failure: bool) -> None:
    assert kind.is_failure is is_failure


def test_severity_is_ordered() -> None:
    assert sorted(Severity) == [Severity.LOW, Severity.MEDIUM, Severity.HIGH, Severity.CRITICAL]
    assert max(Severity.HIGH, Severity.LOW, Severity.MEDIUM) is Severity.HIGH
