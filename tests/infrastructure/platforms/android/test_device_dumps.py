# SPDX-License-Identifier: Apache-2.0
"""The dropbox and `exit-info` parsers, on golden samples and by hand."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from bombarda.domain.crash import CrashKind
from bombarda.infrastructure.platforms.android.device_dumps import (
    ExitRecord,
    parse_dropbox_anrs,
    parse_exit_info,
)

GOLDEN = Path(__file__).resolve().parents[3] / "golden" / "android"
ONE_HOUR = timedelta(hours=1)


def read(relative: str) -> str:
    return (GOLDEN / relative).read_text(encoding="utf-8", errors="replace")


@pytest.mark.parametrize(("android", "frames"), [("android16", 16), ("android10", 13)])
def test_the_anr_entries_of_dropbox_have_the_main_thread_of_their_process(
    android: str, frames: int
) -> None:
    dumps = parse_dropbox_anrs(read(f"dropbox/{android}/dropbox-data_app_anr.txt"), ONE_HOUR)

    assert [d.process for d in dumps] == ["dev.bombarda.crashlab"] * 2
    first = dumps[0]
    assert first.time.utcoffset() == timedelta()
    assert first.time.date() == datetime(2026, 12, 8).date()
    assert len(first.frames) == frames
    assert (first.frames[0].owner, first.frames[0].symbol) == ("java.lang.Thread", "sleep")
    assert first.frames[-1].owner == "com.android.internal.os.ZygoteInit"
    assert any(f.owner == "dev.bombarda.crashlab.HangReceiver" for f in first.frames)
    assert dumps[0].pid != dumps[1].pid


def test_the_time_of_an_entry_is_converted_with_the_offset_of_the_device() -> None:
    text = read("dropbox/android16/dropbox-data_app_anr.txt")

    local = parse_dropbox_anrs(text, timedelta())[0].time
    utc = parse_dropbox_anrs(text, ONE_HOUR)[0].time

    assert local - utc == ONE_HOUR


@pytest.mark.parametrize(
    "text",
    [
        "",
        "Drop box contents: 0 entries\n(No entries found.)",
        "====================\nnot a heading\nProcess: p\nPID: 1",
        "====================\n2026-12-08 19:00:11 data_app_anr (x)\nProcess: p\nPID: x",
        "====================\n2026-12-08 19:00:11 data_app_anr (x)\nPID: 4",
    ],
)
def test_what_is_not_an_anr_entry_is_not_one(text: str) -> None:
    assert parse_dropbox_anrs(text, ONE_HOUR) == []


def test_an_entry_with_no_main_thread_has_no_frames() -> None:
    text = (
        "====================\n2026-12-08 19:00:11 data_app_anr (x)\nProcess: p\nPID: 4\n"
        "----- pid 4 at 2026-12-08 19:00:11 -----\n"
    )

    [dump] = parse_dropbox_anrs(text, ONE_HOUR)

    assert dump.frames == ()


def test_the_exit_info_of_android_16_gives_how_each_process_ended() -> None:
    records = parse_exit_info(
        read("exit-info/android16/exit-info-5-after-anr-killed-by-system.txt"), ONE_HOUR
    )

    assert [(r.pid, r.reason, r.kind) for r in records] == [
        (6381, 6, CrashKind.ANR),
        (5506, 10, None),
        (5133, 5, CrashKind.NATIVE),
        (4950, 4, CrashKind.JAVA),
    ]
    anr, _, native, java = records
    assert anr.error_type == "Broadcast of Intent"
    assert (native.error_type, native.status) == ("SIGSEGV", 11)
    assert java.error_type == "Unknown crash"
    assert anr.time == datetime(2026, 12, 8, 18, 0, 38, 420000, tzinfo=UTC)


def test_android_10_has_no_exit_info() -> None:
    text = read("exit-info/android10/exit-info-1-after-java.txt")

    assert parse_exit_info(text, ONE_HOUR) == []


@pytest.mark.parametrize(
    ("status", "signal"), [(6, "SIGABRT"), (11, "SIGSEGV"), (99, "Native crash")]
)
def test_a_native_end_gets_the_signal_of_its_number(status: int, signal: str) -> None:
    record = ExitRecord(datetime(2026, 1, 1, tzinfo=UTC), 1, "p", 5, status, "crash")

    assert record.error_type == signal
