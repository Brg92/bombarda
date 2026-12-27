# SPDX-License-Identifier: Apache-2.0
"""Logging of a command: one line on standard error for each record (ADR-0038)."""

import contextlib
import logging
import sys
from collections.abc import Callable, Generator

from bombarda.application.session.bus import TRACEBACK_RECORD
from bombarda.domain.text import one_line
from bombarda.infrastructure.platforms import NOT_READY_RECORD


class _OneLineFormatter(logging.Formatter):
    """One line for each record, without a traceback.

    A record marked `TRACEBACK_RECORD` holds a traceback that was masked: it keeps its lines,
    each escaped like any other (ADR-0058).
    """

    def format(self, record: logging.LogRecord) -> str:
        if getattr(record, TRACEBACK_RECORD, False):
            message = "\n".join(one_line(line) for line in record.getMessage().split("\n"))
        else:
            message = one_line(record.getMessage())
        if record.levelno >= logging.ERROR:
            return f"Error: {message}"
        if record.levelno >= logging.WARNING:
            return f"Warning: {message}"
        return message


LogFilter = Callable[[logging.LogRecord], bool]


def not_in_the_listing(record: logging.LogRecord) -> bool:
    """Whether `list` has to show a record: a device that is not ready is in its answer."""
    return not hasattr(record, NOT_READY_RECORD)


@contextlib.contextmanager
def logging_to_stderr(shown: LogFilter | None = None) -> Generator[None]:
    """Show on stderr the warnings of anyone and what Bombarda reports (ADR-0038).

    With `shown`, only the records it accepts.
    """
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(_OneLineFormatter())
    if shown is not None:
        handler.addFilter(shown)
    root, project = logging.getLogger(), logging.getLogger("bombarda")
    level = project.level
    root.addHandler(handler)
    project.setLevel(logging.INFO)
    try:
        yield
    finally:
        project.setLevel(level)
        root.removeHandler(handler)
