# SPDX-License-Identifier: Apache-2.0
"""A masked traceback keeps its lines on standard error, each escaped (ADR-0058)."""

import logging

import pytest

from bombarda.application.session.bus import log_masked_traceback
from bombarda.cli.log_setup import logging_to_stderr
from bombarda.domain.secret import Placeholder, Secret


def test_a_masked_traceback_keeps_its_lines_and_escapes_them(
    capsys: pytest.CaptureFixture[str],
) -> None:
    secrets = {Placeholder.PASSWORD: Secret("hunter2-secret")}
    logger = logging.getLogger("bombarda.test")

    with logging_to_stderr():
        try:
            raise ValueError("\x1b[2J hunter2-secret")
        except ValueError as error:
            log_masked_traceback(logger, "it failed", error, secrets)
        logger.error("one\ntwo")

    lines = capsys.readouterr().err.splitlines()
    assert lines[0] == "Error: it failed"
    assert lines[1] == "Traceback (most recent call last):"
    assert lines[-2] == "ValueError: \\x1b[2J {{password}}"
    assert lines[-1] == "Error: one\\ntwo"
