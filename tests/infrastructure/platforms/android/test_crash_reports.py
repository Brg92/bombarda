# SPDX-License-Identifier: Apache-2.0
"""The parsers of crash reports, on golden samples first and on hand-made lines after."""

from datetime import timedelta

import pytest

from bombarda.domain.crash import CrashKind
from bombarda.domain.stack_trace import StackFrame
from bombarda.infrastructure.platforms.android.crash_reports import (
    LogReport,
    LogScanner,
    anr_category,
    deepest_with_frames,
    parse_throwable,
    signal_for,
)
from bombarda.infrastructure.platforms.android.logcat_lines import LogLine
from tests.infrastructure.platforms.android.logcat_samples import EPOCH, scan_sample

ANDROID = ("android16", "android10")


def of_kind(reports: list[LogReport], kind: CrashKind) -> list[LogReport]:
    return [report for report in reports if report.kind is kind]


# --- golden samples -----------------------------------------------------------------------


@pytest.mark.parametrize("android", ANDROID)
def test_the_dummy_java_crash_is_read_with_its_cause(android: str) -> None:
    [crash] = of_kind(scan_sample(f"{android}/dummy-java-stream.log"), CrashKind.JAVA)

    assert crash.process == "dev.bombarda.dummy"
    assert crash.pid is not None
    assert crash.error_type == "java.lang.NullPointerException"
    assert crash.stack is not None
    assert crash.stack.error_type == "java.lang.RuntimeException"
    assert crash.stack.message is not None
    assert crash.stack.message.startswith("Unable to start activity ComponentInfo{")
    assert crash.stack.cause is not None
    assert crash.stack.cause.error_type == "java.lang.NullPointerException"
    assert crash.stack.cause.frames[0].owner == "dev.bombarda.dummy.ProfileActivity"
    assert deepest_with_frames(crash.stack) is crash.stack.cause
    assert crash.raw.startswith("FATAL EXCEPTION: main\nProcess: dev.bombarda.dummy, PID:")


@pytest.mark.parametrize("android", ANDROID)
def test_the_dummy_native_crash_has_its_signal_and_its_library_frames(android: str) -> None:
    [crash] = of_kind(scan_sample(f"{android}/dummy-native-stream.log"), CrashKind.NATIVE)

    assert (crash.process, crash.error_type) == ("dev.bombarda.dummy", "SIGSEGV")
    assert crash.stack is not None
    first = crash.stack.frames[0]
    assert first.owner.endswith("/lib/x86_64/libdummy.so")
    assert first.symbol == "Java_dev_bombarda_dummy_NativeCrash_nativeReadTarget"
    assert first.offset == 0x65A
    assert all("+" not in (frame.symbol or "") for frame in crash.stack.frames)
    assert len(crash.stack.frames) > 30


@pytest.mark.parametrize("android", ANDROID)
def test_the_dummy_anr_has_its_category_and_no_stack(android: str) -> None:
    [anr] = of_kind(scan_sample(f"{android}/dummy-anr-stream.log"), CrashKind.ANR)

    assert (anr.process, anr.error_type, anr.stack) == (
        "dev.bombarda.dummy",
        "Input dispatching timed out",
        None,
    )
    assert anr.pid is not None


@pytest.mark.parametrize("android", ANDROID)
def test_the_low_noise_of_the_dummy_app_is_read_at_each_process_start(android: str) -> None:
    reports = scan_sample(f"{android}/dummy-low-stream.log")

    [non_fatal] = of_kind(reports, CrashKind.NON_FATAL)
    [strict] = of_kind(reports, CrashKind.STRICT_MODE)
    assert len(reports) == 2
    assert non_fatal.error_type == "java.lang.IllegalStateException"
    assert non_fatal.process is None
    assert non_fatal.stack is not None
    assert non_fatal.stack.message is not None
    assert non_fatal.stack.message.startswith("LOW-01")
    assert strict.error_type == "android.os.strictmode.DiskReadViolation"
    assert strict.pid == non_fatal.pid


@pytest.mark.parametrize("android", ANDROID)
def test_a_crash_of_another_app_is_a_report_with_its_own_process(android: str) -> None:
    reports = scan_sample(f"{android}/dummy-other-app-stream.log")

    [crash] = of_kind(reports, CrashKind.JAVA)
    assert crash.process == "dev.bombarda.dummy"


@pytest.mark.parametrize("android", ANDROID)
def test_a_flood_with_no_report_in_the_log_yields_no_report(android: str) -> None:
    assert scan_sample(f"{android}/dummy-flood-stream.log") == []


@pytest.mark.parametrize(
    ("relative", "counts"),
    [
        ("android16/logcat-stream-50java-10native-5anr.log", (50, 10, 5)),
        ("android10/logcat-stream-50java-10native-5anr.log", (50, 10, 5)),
        ("android16/logcat-unfiltered-stream-4java-2native-1anr.log", (4, 2, 1)),
        ("android10/logcat-unfiltered-stream-2java-10native-1anr.log", (2, 10, 1)),
    ],
)
def test_every_crash_of_a_run_is_found_once(relative: str, counts: tuple[int, int, int]) -> None:
    reports = scan_sample(relative)

    java, native, anr = (
        of_kind(reports, kind) for kind in (CrashKind.JAVA, CrashKind.NATIVE, CrashKind.ANR)
    )
    assert (len(java), len(native), len(anr)) == counts
    assert {report.process for report in java + native + anr} == {"dev.bombarda.crashlab"}
    assert len({report.pid for report in java + native}) == counts[0] + counts[1]
    assert all(report.stack is not None for report in java + native)
    assert {report.error_type for report in native} <= {"SIGSEGV", "SIGABRT", "SIGBUS", "SIGILL"}


@pytest.mark.parametrize("android", ANDROID)
@pytest.mark.parametrize(
    "relative", ["logcat-caught-and-strictmode.log", "logcat-unfiltered-caught-and-strictmode.log"]
)
def test_five_caught_exceptions_and_fifteen_violations_are_counted(
    android: str, relative: str
) -> None:
    reports = scan_sample(f"{android}/{relative}")

    assert len(of_kind(reports, CrashKind.NON_FATAL)) == 5
    assert len(of_kind(reports, CrashKind.STRICT_MODE)) == 15
    assert len(reports) == 20


# --- the throwable parser -----------------------------------------------------------------


def test_a_throwable_has_its_message_its_frames_and_its_cause() -> None:
    trace = parse_throwable(
        [
            "java.lang.IllegalStateException: outer: with a colon",
            "\tat a.b.C.run(C.java:10)",
            "\tat a.b.C.<init>(C.java:5)",
            "Caused by: java.io.IOException: disk",
            "\tat a.b.D.read(Native Method)",
            "\t... 2 more",
        ]
    )

    assert trace is not None
    assert (trace.error_type, trace.message) == (
        "java.lang.IllegalStateException",
        "outer: with a colon",
    )
    assert trace.frames == (
        StackFrame("a.b.C", "run", "C.java", 10),
        StackFrame("a.b.C", "<init>", "C.java", 5),
    )
    assert trace.cause is not None
    assert trace.cause.error_type == "java.io.IOException"
    assert trace.cause.frames == (StackFrame("a.b.D", "read", "Native Method", None),)
    assert trace.cause.cause is None


def test_a_message_over_several_lines_is_kept_whole() -> None:
    trace = parse_throwable(["java.lang.Exception: first", "second", "\tat a.B.c(B.java:1)"])

    assert trace is not None
    assert trace.message == "first\nsecond"


def test_a_suppressed_throwable_does_not_leak_its_frames() -> None:
    trace = parse_throwable(
        [
            "java.lang.Exception: outer",
            "\tat a.B.c(B.java:1)",
            "\tSuppressed: java.lang.Error: hidden",
            "\t\tat x.Y.z(Y.java:2)",
            "\t\t... 1 more",
        ]
    )

    assert trace is not None
    assert trace.frames == (StackFrame("a.B", "c", "B.java", 1),)
    assert trace.cause is None


def test_a_frame_with_a_module_prefix_or_no_line_is_read() -> None:
    trace = parse_throwable(
        [
            "java.lang.Exception",
            "\tat java.base/java.lang.Thread.run(Thread.java:1583)",
            "\tat a.B.c(Unknown Source)",
        ]
    )

    assert trace is not None
    assert trace.frames == (
        StackFrame("java.lang.Thread", "run", "Thread.java", 1583),
        StackFrame("a.B", "c", "Unknown Source", None),
    )


@pytest.mark.parametrize(
    "lines", [[], ["not a throwable"], ["\tat a.B.c(B.java:1)"], ["ashmem: Pinning is deprecated"]]
)
def test_what_prints_no_throwable_is_none(lines: list[str]) -> None:
    assert parse_throwable(lines) is None


def test_the_signing_trace_is_the_deepest_one_with_frames() -> None:
    trace = parse_throwable(
        [
            "a.Outer: x",
            "\tat a.B.c(B.java:1)",
            "Caused by: a.Middle: y",
            "\tat a.B.d(B.java:2)",
            "Caused by: a.Bare",
        ]
    )

    assert trace is not None
    assert deepest_with_frames(trace).error_type == "a.Middle"


# --- categories and signals ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("reason", "category"),
    [
        (
            "Input dispatching timed out (ff56 dev.x/.Main is not responding. Waited 5000ms)",
            "Input dispatching timed out",
        ),
        ("Broadcast of Intent { act=a.b flg=0x10 cmp=dev.x/.R }", "Broadcast of Intent"),
        ("executing service dev.x/.Svc", "executing service"),
        (
            "Context.startForegroundService() did not then call Service.startForeground()",
            "Context.startForegroundService",
        ),
        ("", "ANR"),
    ],
)
def test_an_anr_reason_loses_its_dynamic_values(reason: str, category: str) -> None:
    assert anr_category(reason).startswith(category)


@pytest.mark.parametrize(
    ("description", "signal"),
    [
        ("Segmentation fault", "SIGSEGV"),
        ("Aborted", "SIGABRT"),
        ("Bus error", "SIGBUS"),
        ("Floating point exception", "SIGFPE"),
        ("Illegal instruction", "SIGILL"),
        ("Trace/breakpoint trap", "SIGTRAP"),
        ("Bad system call", "SIGSYS"),
        ("something else", "Native crash"),
    ],
)
def test_a_native_record_description_names_a_signal(description: str, signal: str) -> None:
    assert signal_for(description) == signal


# --- the scanner on lines made by hand ----------------------------------------------------


def entry(
    message: str,
    *,
    at: float = 0.0,
    tag: str = "App",
    level: str = "E",
    pid: int = 100,
    tid: int = 100,
) -> LogLine:
    return LogLine(EPOCH + timedelta(seconds=at), pid, tid, level, tag, message)


def scan(lines: list[LogLine]) -> list[LogReport]:
    scanner = LogScanner()
    reports: list[LogReport] = []
    for line in lines:
        reports += scanner.feed(line, line.time.timestamp() - EPOCH.timestamp())
    return reports + scanner.flush()


FRAMES = ["java.lang.IllegalStateException: boom", "\tat a.B.c(B.java:1)"]


def block(
    messages: list[str], *, tag: str = "App", level: str = "E", pid: int = 100, tid: int = 100
) -> list[LogLine]:
    return [entry(message, tag=tag, level=level, pid=pid, tid=tid) for message in messages]


def test_a_logged_throwable_is_a_non_fatal_report_of_the_pid_that_logged_it() -> None:
    [report] = scan(block(["handled", *FRAMES], pid=77))

    assert (report.kind, report.pid, report.process) == (CrashKind.NON_FATAL, 77, None)
    assert report.error_type == "java.lang.IllegalStateException"
    assert report.raw.startswith("handled\n")


def test_two_throwables_logged_one_after_the_other_by_one_thread_are_two_reports() -> None:
    lines = block(["handled seq=1", *FRAMES, "handled seq=2", *FRAMES])

    assert len(scan(lines)) == 2


def test_an_error_with_no_frames_is_not_a_report() -> None:
    assert scan(block(["ashmem: Pinning is deprecated since Android Q."])) == []


def test_only_error_level_lines_can_be_a_non_fatal_report() -> None:
    assert scan(block(FRAMES, level="W")) == []


@pytest.mark.parametrize("tag", ["libc", "AndroidRuntime"])
def test_the_tags_of_other_reports_are_not_non_fatal(tag: str) -> None:
    assert scan(block(FRAMES, tag=tag)) == []


def test_blocks_of_two_threads_that_interleave_stay_apart() -> None:
    first = block(["a", *FRAMES], tid=1)
    second = block(["b", *FRAMES], tid=2)
    lines = [line for pair in zip(first, second, strict=True) for line in pair]

    reports = scan(lines)

    assert len(reports) == 2
    assert {report.raw.split("\n")[0] for report in reports} == {"a", "b"}


def test_a_block_is_complete_only_after_it_has_been_quiet() -> None:
    scanner = LogScanner(quiet=0.5)
    reports: list[LogReport] = []
    for line in block(["handled", *FRAMES]):
        reports += scanner.feed(line, 0.0)

    assert reports == []
    assert scanner.close_quiet(0.4) == []
    assert len(scanner.close_quiet(0.5)) == 1
    assert scanner.close_quiet(9.0) == []


def test_a_line_of_another_block_closes_the_blocks_that_have_been_quiet() -> None:
    scanner = LogScanner(quiet=0.5)
    for line in block(["handled", *FRAMES], pid=1):
        scanner.feed(line, 0.0)

    reports = scanner.feed(entry("later", pid=2), 1.0)

    assert [report.pid for report in reports] == [1]


def test_the_pids_that_nobody_wants_are_not_even_kept() -> None:
    scanner = LogScanner(wants_pid=lambda pid: pid == 1)
    kept = [report for line in block(["x", *FRAMES], pid=2) for report in scanner.feed(line, 0.0)]

    assert kept + scanner.flush() == []


def test_a_strict_mode_violation_is_read_with_its_class_and_frames() -> None:
    lines = block(
        [
            "StrictMode policy violation; ~duration=3 ms: android.os.strictmode.DiskReadViolation",
            "\tat android.os.StrictMode.onReadFromDisk(StrictMode.java:1)",
        ],
        tag="StrictMode",
        level="D",
    )

    [report] = scan(lines)

    assert report.kind is CrashKind.STRICT_MODE
    assert report.error_type == "android.os.strictmode.DiskReadViolation"
    assert report.stack is not None
    assert len(report.stack.frames) == 1


def test_a_strict_mode_line_with_no_violation_header_is_ignored() -> None:
    assert scan(block(["\tat a.B.c(B.java:1)"], tag="StrictMode", level="D")) == []


def test_an_open_block_that_grows_too_long_is_closed_and_started_again() -> None:
    scanner = LogScanner()
    reports: list[LogReport] = []
    for _ in range(1000):
        for line in block(["handled", *FRAMES]):
            reports += scanner.feed(line, 0.0)

    assert 0 < len(reports + scanner.flush()) <= 1000


def test_too_many_open_blocks_close_the_oldest() -> None:
    scanner = LogScanner(quiet=1000.0)
    reports: list[LogReport] = []
    for tid in range(300):
        for line in block(["x", *FRAMES], tid=tid + 1):
            reports += scanner.feed(line, float(tid))

    assert len(reports) == 300 - 256


NATIVE_HEADER = [
    "*** *** *** *** *** *** *** *** *** *** *** *** *** *** *** ***",
    "pid: 4242, tid: 4242, name: .app  >>> com.example:svc <<<",
    "signal 6 (SIGABRT), code -1 (SI_QUEUE), fault addr --------",
    "Cause: foo",
    "backtrace:",
]


def native_frames(*frames: str) -> list[LogLine]:
    messages = [*NATIVE_HEADER, *(f"      #{n:02d} pc {frame}" for n, frame in enumerate(frames))]
    return block(messages, tag="DEBUG", level="F", pid=900, tid=900)


def test_a_native_report_takes_the_process_the_pid_and_the_signal_of_its_dump() -> None:
    [report] = scan(native_frames("0000000000000a00  /system/lib64/libc.so (abort+164)"))

    assert (report.kind, report.process, report.pid, report.error_type) == (
        CrashKind.NATIVE,
        "com.example:svc",
        4242,
        "SIGABRT",
    )
    assert report.stack is not None
    assert report.stack.message == "foo"


@pytest.mark.parametrize(
    ("text", "owner", "symbol", "offset"),
    [
        (
            "0000000000000a00  /system/lib64/libc.so (abort+164)",
            "/system/lib64/libc.so",
            "abort",
            0xA00,
        ),
        (
            "0000000000000a00  /system/lib64/libc.so (abort+164) (BuildId: 4a9b1c)",
            "/system/lib64/libc.so",
            "abort",
            0xA00,
        ),
        ("0000000000000a00  /system/lib64/libc.so", "/system/lib64/libc.so", None, 0xA00),
        (
            "0000000000000a00  /data/app/x/base.apk (offset 0x1000) (a.B.run+0)",
            "/data/app/x/base.apk",
            "a.B.run",
            0xA00,
        ),
        (
            (
                "0000000000000a00  /apex/libart.so"
                " (art::ArtMethod::Invoke(art::Thread*, char const*)+261) (BuildId: 44)"
            ),
            "/apex/libart.so",
            "art::ArtMethod::Invoke(art::Thread*, char const*)",
            0xA00,
        ),
        (
            "0000000000000a00  [anon:dalvik-classes.dex extracted in memory from /x/base.apk]",
            "[anon:dalvik-classes.dex extracted in memory from /x/base.apk]",
            None,
            0xA00,
        ),
        (
            "0000000000000a00  /memfd:jit-cache (deleted)",
            "/memfd:jit-cache (deleted)",
            None,
            0xA00,
        ),
    ],
)
def test_a_native_frame_keeps_its_library_and_its_symbol_without_the_offset(
    text: str, owner: str, symbol: str | None, offset: int
) -> None:
    [report] = scan(native_frames(text))

    assert report.stack is not None
    assert report.stack.frames == (StackFrame(owner, symbol, offset=offset),)


def test_a_dump_that_is_not_a_crash_is_not_a_report() -> None:
    assert scan(block(["Build fingerprint: 'x'", "Cmdline: y"], tag="DEBUG", level="F")) == []


def test_an_anr_with_no_pid_line_is_still_a_report_of_its_process() -> None:
    [report] = scan(
        block(
            ["ANR in com.example (com.example/.Main)", "Reason: Broadcast of Intent { a }"],
            tag="ActivityManager",
        )
    )

    assert (report.kind, report.process, report.pid, report.error_type) == (
        CrashKind.ANR,
        "com.example",
        None,
        "Broadcast of Intent",
    )


def test_the_raw_text_of_a_report_is_bounded() -> None:
    long = "x" * 30_000
    [report] = scan(block(["handled", long, *FRAMES]))

    assert report.raw.endswith("[truncated]")
    assert len(report.raw) < 20_100
