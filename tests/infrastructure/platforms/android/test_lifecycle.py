# SPDX-License-Identifier: Apache-2.0
"""Reading the answers about the launcher activity, the start and the process of an app."""

from datetime import UTC, datetime

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import PortError
from bombarda.domain.identity import PackageName
from bombarda.infrastructure.platforms.android.lifecycle import (
    no_launcher,
    parse_device_epoch,
    parse_launcher,
    parse_pidof,
    start_failure,
)

APP = PackageName("com.example.app")
PRIORITY = "priority=0 preferredOrder=0 match=0x108000 specificIndex=-1 isDefault=false"


@pytest.mark.parametrize(
    ("output", "component"),
    [
        (f"{PRIORITY}\ncom.example.app/.MainActivity\n", "com.example.app/.MainActivity"),
        (
            f"2 activities found:\n  {PRIORITY}\n  com.example.app/.A$B\n  {PRIORITY}\n"
            "  com.example.app/.Other\n",
            "com.example.app/.A$B",
        ),
        ("com.example.app/com.library.Entry\r\n", "com.example.app/com.library.Entry"),
        ("No activity found\n", None),
        ("", None),
        # The chooser the system shows for several launcher activities.
        (f"{PRIORITY}\nandroid/com.android.internal.app.ResolverActivity\n", None),
        ("com.example.apple/.MainActivity\n", None),
    ],
)
def test_finds_the_launcher_activity_of_the_app(output: str, component: str | None) -> None:
    assert parse_launcher(output, APP) == component


@given(st.text())
def test_a_launcher_activity_is_always_one_of_the_app(output: str) -> None:
    component = parse_launcher(output, APP)

    assert component is None or component.startswith("com.example.app/")


@pytest.mark.parametrize(
    ("output", "message"),
    [
        ("No activity found\n", "no launcher activity$"),
        ("", "no launcher activity$"),
        ("Error: bad component\n", "no launcher activity: Error: bad component$"),
    ],
)
def test_says_that_an_app_cannot_be_launched(output: str, message: str) -> None:
    assert str(no_launcher(output, APP)).startswith("com.example.app cannot be launched")
    with pytest.raises(Exception, match=message):
        raise no_launcher(output, APP)


STARTED = (
    "Stopping: com.example.app\n"
    "Starting: Intent { cmp=com.example.app/.MainActivity }\n"
    "Status: ok\nLaunchState: COLD\nActivity: com.example.app/.MainActivity\n"
    "TotalTime: 250\nWaitTime: 260\nComplete\n"
)


def test_reads_a_start_that_succeeded() -> None:
    assert start_failure(STARTED) is None
    assert start_failure(STARTED.replace("\n", "\r\n")) is None


@pytest.mark.parametrize("status", ["", "Status: timeout\nComplete\n"])
def test_an_activity_that_did_not_draw_was_still_started(status: str) -> None:
    assert start_failure(f"Stopping: a.b\nStarting: Intent {{ cmp=a.b/.C }}\n{status}") is None


@pytest.mark.parametrize(
    ("output", "failure"),
    [
        (
            "Starting: Intent { cmp=a.b/.C }\nError type 3\n"
            "Error: Activity class {a.b/a.b.C} does not exist.\n",
            "Error type 3; Error: Activity class {a.b/a.b.C} does not exist.",
        ),
        (
            "java.lang.SecurityException: Permission Denial: starting Intent\n",
            "java.lang.SecurityException: Permission Denial: starting Intent",
        ),
        ("cmd: Can't find service: activity\n", "cmd: Can't find service: activity"),
        ("", "the start command printed nothing"),
    ],
)
def test_says_why_a_start_failed(output: str, failure: str) -> None:
    assert start_failure(output) == failure


@pytest.mark.parametrize(
    ("output", "running"), [("", False), ("\n", False), ("1234\n", True), ("12 34\r\n", True)]
)
def test_reads_pidof(output: str, running: bool) -> None:
    assert parse_pidof(output) is running


def test_refuses_an_answer_that_is_not_process_ids() -> None:
    with pytest.raises(PortError, match="pidof: not found"):
        parse_pidof("/system/bin/sh: pidof: not found\n")


@given(st.lists(st.integers(0, 10**7)))
def test_runs_exactly_when_there_is_an_id(ids: list[int]) -> None:
    assert parse_pidof(" ".join(map(str, ids))) is bool(ids)


@pytest.mark.parametrize(
    ("output", "expected"),
    [
        ("1797704330.454312777\n", datetime(2026, 12, 19, 18, 18, 50, 454312, tzinfo=UTC)),
        ("1797704330.5", datetime(2026, 12, 19, 18, 18, 50, 500000, tzinfo=UTC)),
        ("1797704330\r\n", datetime(2026, 12, 19, 18, 18, 50, tzinfo=UTC)),
    ],
)
def test_reads_the_device_time(output: str, expected: datetime) -> None:
    assert parse_device_epoch(output) == expected


@pytest.mark.parametrize("output", ["", "date: not found", "-5.2", "1797704330.", "17,5"])
def test_refuses_a_clock_that_is_not_a_number_of_seconds(output: str) -> None:
    with pytest.raises(PortError, match="clock of the device"):
        parse_device_epoch(output)
