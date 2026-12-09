# SPDX-License-Identifier: Apache-2.0
"""The shape of the ports. Their behavior is covered by the suites in `tests/contracts/`."""

import inspect
from abc import ABC

import pytest

from bombarda.domain.ports import CrashSentinel, CrashWatch, DeviceDriver, StaticAnalyzer

ASYNC_METHODS = [
    (DeviceDriver, "list_devices"),
    (DeviceDriver, "list_apps"),
    (DeviceDriver, "install"),
    (DeviceDriver, "fetch_artifact"),
    (DeviceDriver, "execute"),
    (DeviceDriver, "is_running"),
    (StaticAnalyzer, "analyze"),
    (CrashWatch, "close"),
    (CrashSentinel, "open"),
]


@pytest.mark.parametrize("port", [DeviceDriver, StaticAnalyzer, CrashWatch, CrashSentinel])
def test_a_port_is_abstract(port: type[ABC]) -> None:
    with pytest.raises(TypeError):
        port()


@pytest.mark.parametrize(("port", "method"), ASYNC_METHODS)
def test_a_port_method_is_asynchronous(port: type[ABC], method: str) -> None:
    assert inspect.iscoroutinefunction(getattr(port, method))


def test_the_events_of_a_watch_are_a_plain_method() -> None:
    # It returns the iterator at once: `async for` takes it without an `await`.
    assert not inspect.iscoroutinefunction(CrashWatch.events)
