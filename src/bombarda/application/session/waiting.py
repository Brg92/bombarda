# SPDX-License-Identifier: Apache-2.0
"""Bounded waits that end by a clock, never by polling (specification §4.C)."""

import asyncio
from collections.abc import Awaitable
from typing import Any, TypeVar

from bombarda.application.session.clock import Clock

_T = TypeVar("_T")


async def reap(*tasks: "asyncio.Future[Any]") -> None:
    """Wait for tasks that were cancelled to end, whatever they ended with."""
    await asyncio.gather(*tasks, return_exceptions=True)


async def wait_at_most(
    clock: Clock, seconds: float, awaitable: Awaitable[_T]
) -> tuple[bool, _T | None]:
    """Wait for `awaitable` for `seconds` of `clock`.

    Return `(True, its result)` when it finished first, and `(False, None)` when the time ran
    out: it is then cancelled and has ended before this returns. What it raises is raised here.
    If this is cancelled, both are cancelled and ended first.
    """
    work = asyncio.ensure_future(awaitable)
    timer = asyncio.ensure_future(clock.sleep(seconds))
    try:
        await asyncio.wait({work, timer}, return_when=asyncio.FIRST_COMPLETED)
    except BaseException:
        work.cancel()
        timer.cancel()
        await reap(work, timer)
        raise
    if work.done():
        timer.cancel()
        await reap(timer)
        return True, work.result()
    work.cancel()
    await reap(work)
    return False, None
