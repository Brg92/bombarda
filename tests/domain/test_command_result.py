# SPDX-License-Identifier: Apache-2.0
"""CommandStatus and CommandResult."""

from bombarda.domain.command_result import CommandResult, CommandStatus


def test_a_result_has_no_detail_by_default() -> None:
    assert CommandResult(CommandStatus.DONE).detail is None


def test_a_failure_can_say_why() -> None:
    result = CommandResult(CommandStatus.FAILED, "no focused field")

    assert (result.status, result.detail) == (CommandStatus.FAILED, "no focused field")
