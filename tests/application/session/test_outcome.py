# SPDX-License-Identifier: Apache-2.0
"""The exit code of a session against the table of state machine §5.7 (ADR-0024, ADR-0026)."""

from datetime import timedelta

import pytest

from bombarda.application.session.outcome import SessionOutcome, exit_code
from bombarda.domain.events import EndReason


def outcome(
    reason: EndReason,
    *,
    findings: bool = False,
    executed: int = 5,
    allowance_used_up: bool = False,
) -> SessionOutcome:
    return SessionOutcome(
        reason=reason,
        setup_time=timedelta(seconds=5),
        active_time=timedelta(seconds=30),
        total_time=timedelta(seconds=40),
        executed_commands=executed,
        has_findings=findings,
        allowance_used_up=allowance_used_up,
    )


@pytest.mark.parametrize(
    ("given", "code"),
    [
        # 0: no crash or ANR, and not inconclusive
        (outcome(EndReason.TIMEOUT), 0),
        (outcome(EndReason.EXHAUSTED, executed=1), 0),
        # 1: at least one crash or ANR, whatever the reason
        (outcome(EndReason.TIMEOUT, findings=True), 1),
        (outcome(EndReason.EXHAUSTED, findings=True, executed=0), 1),
        (outcome(EndReason.CRASH_LOOP, findings=True), 1),
        (outcome(EndReason.TIMEOUT, findings=True, allowance_used_up=True), 1),
        (outcome(EndReason.INTERRUPTED, findings=True), 1),
        # 2: an error, even with findings
        (outcome(EndReason.ERROR), 2),
        (outcome(EndReason.ERROR, findings=True), 2),
        # 3: inconclusive
        (outcome(EndReason.EXHAUSTED, executed=0), 3),
        (outcome(EndReason.CRASH_LOOP), 3),
        (outcome(EndReason.TIMEOUT, allowance_used_up=True), 3),
        (outcome(EndReason.INTERRUPTED), 3),
    ],
)
def test_the_exit_code_follows_the_table(given: SessionOutcome, code: int) -> None:
    assert exit_code(given) == code


@pytest.mark.parametrize("reason", list(EndReason))
@pytest.mark.parametrize("findings", [False, True])
@pytest.mark.parametrize("executed", [0, 3])
@pytest.mark.parametrize("used_up", [False, True])
def test_every_outcome_has_one_of_the_four_codes(
    reason: EndReason, findings: bool, executed: int, used_up: bool
) -> None:
    given = outcome(reason, findings=findings, executed=executed, allowance_used_up=used_up)

    assert exit_code(given) in {0, 1, 2, 3}
