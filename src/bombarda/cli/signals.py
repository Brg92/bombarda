# SPDX-License-Identifier: Apache-2.0
"""The asynchronous work of a command, which a stop signal cancels (ADR-0038)."""

import asyncio
import contextlib
import logging
import os
import signal
import sys
from collections.abc import Callable, Coroutine
from pathlib import Path
from typing import Any, TextIO, TypeVar

import typer

from bombarda.cli.log_setup import LogFilter, logging_to_stderr

# The signals that end the work of a command, which then exits 128 plus their number (ADR-0024).
_STOP_SIGNALS = (signal.SIGHUP, signal.SIGINT, signal.SIGTERM)

_logger = logging.getLogger(__name__)

_Result = TypeVar("_Result")


async def _cancel_on_signal(
    work: Callable[[], Coroutine[Any, Any, _Result]], received: list[int]
) -> _Result:
    """Run `work` and cancel it on the first stop signal, which is added to `received`.

    Later ones do nothing, so that the teardown of the work can end (ADR-0038).
    """
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    assert task is not None

    def stop(number: int) -> None:
        if not received:
            received.append(number)
            task.cancel()

    # A signal ignored from the start stays ignored, so that `nohup` keeps working.
    handled = [number for number in _STOP_SIGNALS if signal.getsignal(number) != signal.SIG_IGN]
    for number in handled:
        loop.add_signal_handler(number, stop, number)
    try:
        return await work()
    finally:
        for number in handled:
            loop.remove_signal_handler(number)
            if received:
                # `work` may end while tasks it started still tear down, which `asyncio.run`
                # waits for after this: a later signal must not end the process in the middle
                # of it. `run_async` puts the handler back when `asyncio.run` has returned.
                signal.signal(number, signal.SIG_IGN)


def run_async(
    work: Callable[[], Coroutine[Any, Any, _Result]], shown: LogFilter | None = None
) -> _Result:
    """Run the asynchronous work of a command, with its logging (ADR-0038).

    A stop signal cancels the work, whose teardown runs, and the command exits 128 plus the
    number of the signal: the signal wins over an error and over the result (ADR-0024).
    """
    received: list[int] = []
    before = {number: signal.getsignal(number) for number in _STOP_SIGNALS}
    with logging_to_stderr(shown):
        try:
            result = asyncio.run(_cancel_on_signal(work, received))
        except (asyncio.CancelledError, Exception) as error:
            if not received:
                raise
            if not isinstance(error, asyncio.CancelledError):
                _logger.error("%s", error)
        else:
            if not received:
                return result
        finally:
            if received:
                for number, handler in before.items():
                    if handler is not None:
                        signal.signal(number, handler)
    # After SIGHUP the terminal may be gone.
    with contextlib.suppress(OSError):
        typer.echo(f"Interrupted by {signal.Signals(received[0]).name}", err=True)
    for stream in (sys.stdout, sys.stderr):
        _discard_if_gone(stream)
    raise typer.Exit(128 + received[0])


def _discard_if_gone(stream: TextIO) -> None:
    """Send what a stream still holds to the null device when it cannot be written.

    When its last flush fails, Python exits 120 instead of the status of the command.
    """
    try:
        stream.flush()
    except OSError:
        with contextlib.suppress(OSError), Path(os.devnull).open("wb") as null:
            os.dup2(null.fileno(), stream.fileno())
