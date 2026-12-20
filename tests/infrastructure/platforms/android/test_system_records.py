# SPDX-License-Identifier: Apache-2.0
"""The `am_crash`, `am_anr` and `am_proc_start` records, on golden samples and by hand."""

from datetime import timedelta

import pytest

from bombarda.domain.crash import CrashKind
from bombarda.infrastructure.platforms.android.logcat_lines import LogLine
from bombarda.infrastructure.platforms.android.system_records import (
    ProcessStart,
    SystemRecord,
    parse_process_start,
    parse_system_record,
)
from tests.infrastructure.platforms.android.logcat_samples import EPOCH, sample_lines

ANDROID = ("android16", "android10")


def records(relative: str) -> list[SystemRecord]:
    return [r for line in sample_lines(relative) if (r := parse_system_record(line))]


def entry(tag: str, message: str) -> LogLine:
    return LogLine(EPOCH + timedelta(seconds=3), 759, 800, "I", tag, message)


@pytest.mark.parametrize("android", ANDROID)
def test_the_java_record_of_the_dummy_app_names_the_cause(android: str) -> None:
    [record] = records(f"{android}/dummy-java-events.log")

    assert (record.kind, record.process, record.error_type) == (
        CrashKind.JAVA,
        "dev.bombarda.dummy",
        "java.lang.NullPointerException",
    )
    assert record.pid is not None
    assert record.detail.startswith("Attempt to invoke virtual method")
    assert "ProfileActivity" not in record.detail


@pytest.mark.parametrize("android", ANDROID)
def test_the_native_record_has_no_pid_of_the_app_and_names_the_signal(android: str) -> None:
    [record] = records(f"{android}/dummy-native-events.log")

    assert (record.kind, record.pid, record.error_type, record.detail) == (
        CrashKind.NATIVE,
        None,
        "SIGSEGV",
        "Segmentation fault",
    )


@pytest.mark.parametrize("android", ANDROID)
def test_the_anr_record_has_the_pid_and_the_category(android: str) -> None:
    [record] = records(f"{android}/dummy-anr-events.log")

    assert (record.kind, record.process, record.error_type) == (
        CrashKind.ANR,
        "dev.bombarda.dummy",
        "Input dispatching timed out",
    )
    assert record.pid is not None
    assert record.detail.startswith("Input dispatching timed out (")


@pytest.mark.parametrize("android", ANDROID)
def test_a_flood_leaves_its_record_with_its_message(android: str) -> None:
    [record] = records(f"{android}/dummy-flood-events.log")

    assert record.error_type == "java.lang.IllegalStateException"
    assert record.detail.startswith("FLOOD-01")


@pytest.mark.parametrize(
    ("relative", "crashes", "anrs"),
    [
        ("android16/logcat-events-50java-10native-5anr.log", 60, 5),
        ("android10/logcat-events-50java-10native-5anr.log", 60, 5),
        ("android16/logcat-unfiltered-events-8crash-2anr.log", 8, 2),
        ("android10/logcat-unfiltered-events-12crash-1anr.log", 12, 1),
    ],
)
def test_every_record_of_a_run_is_read(relative: str, crashes: int, anrs: int) -> None:
    found = records(relative)

    assert sum(r.kind is not CrashKind.ANR for r in found) == crashes
    assert sum(r.kind is CrashKind.ANR for r in found) == anrs
    assert {r.process for r in found} == {"dev.bombarda.crashlab"}
    assert all((r.pid is None) == (r.kind is CrashKind.NATIVE) for r in found)
    assert all(
        r.error_type.startswith(("java.", "SIG", "Native", "Broadcast", "Input")) for r in found
    )


@pytest.mark.parametrize(
    ("message", "detail"),
    [
        ("[1,0,p.q,8,a.B,boom,F.java,17]", "boom"),  # Android 10
        ("[1,0,p.q,8,a.B,boom,F.java,17,0]", "boom"),  # Android 16
        ("[1,0,p.q,8,a.B,a, b,1,2,F.java,17,0]", "a, b,1,2"),  # commas and numbers in the message
        ("[1,0,p.q,8,a.B,,F.java,17,0]", ""),
        ("[1,0,p.q,8,a.B]", ""),
    ],
)
def test_the_message_of_a_crash_record_is_told_from_the_fields_at_its_end(
    message: str, detail: str
) -> None:
    record = parse_system_record(entry("am_crash", message))

    assert record is not None
    assert (record.pid, record.process, record.error_type, record.detail) == (
        1,
        "p.q",
        "a.B",
        detail,
    )


def test_a_crash_record_with_no_class_is_an_unknown_crash() -> None:
    record = parse_system_record(entry("am_crash", "[1,0,p.q,8,,m,F.java,1]"))

    assert record is not None
    assert record.error_type == "Unknown crash"


def test_an_unknown_native_description_stays_a_native_crash() -> None:
    record = parse_system_record(entry("am_crash", "[759,0,p.q,8,Native crash,Odd,unknown,0,0]"))

    assert record is not None
    assert (record.kind, record.error_type) == (CrashKind.NATIVE, "Native crash")


@pytest.mark.parametrize(
    "message",
    ["", "garbage", "[x,0,p,8,a.B]", "[1,0,,8,a.B,m,F,1]", "[1,0,p]", "1,0,p,8,a.B"],
)
def test_a_record_that_is_not_one_is_ignored(message: str) -> None:
    assert parse_system_record(entry("am_crash", message)) is None


def test_other_tags_are_not_records() -> None:
    assert parse_system_record(entry("am_kill", "[1,0,p.q,8,a.B,m,F.java,1]")) is None


def test_an_anr_reason_may_hold_commas() -> None:
    record = parse_system_record(entry("am_anr", "[0,321,p.q,8,Broadcast of Intent { a, b }]"))

    assert record is not None
    assert (record.pid, record.error_type, record.detail) == (
        321,
        "Broadcast of Intent",
        "Broadcast of Intent { a, b }",
    )


def test_a_process_start_gives_the_pid_and_the_process() -> None:
    start = parse_process_start(
        entry("am_proc_start", "[0,9503,10228,dev.bombarda.dummy:svc,service,{a/b}]")
    )

    assert start == ProcessStart(9503, "dev.bombarda.dummy:svc")


@pytest.mark.parametrize("message", ["[0,x,1,p,s,{c}]", "[0,1,1,,s,{c}]", "[0,1]", "nope"])
def test_a_process_start_that_is_not_one_is_ignored(message: str) -> None:
    assert parse_process_start(entry("am_proc_start", message)) is None


def test_the_process_starts_of_a_sample_are_read() -> None:
    starts = [
        s
        for line in sample_lines("android16/dummy-java-events.log")
        if (s := parse_process_start(line))
    ]

    assert ProcessStart(9503, "dev.bombarda.dummy") in starts
