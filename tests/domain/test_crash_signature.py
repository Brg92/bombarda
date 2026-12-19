# SPDX-License-Identifier: Apache-2.0
"""CrashSignature and signature_of (ADR-0048).

Frames marked with a sample file were transcribed by hand from `tests/golden/android/`.
"""

from datetime import UTC, datetime

import pytest

from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource
from bombarda.domain.crash_signature import (
    MAX_SIGNATURE_FRAMES,
    CrashSignature,
    SignaturePrecision,
    signature_of,
)
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.stack_trace import StackFrame, StackTrace

APP = ("dev.bombarda.crashlab",)
NOW = datetime(2026, 12, 8, 17, 59, 46, tzinfo=UTC)

# logcat/android16/logcat-buffer-crash.log, FATAL EXCEPTION of pid 4950
JAVA_FRAMES = (
    StackFrame("dev.bombarda.crashlab.MainActivity", "handle$lambda$0", "MainActivity.kt", 36),
    StackFrame(
        "dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda0",
        "run",
        "D8$$SyntheticClass",
        None,
    ),
    StackFrame("android.os.Handler", "handleCallback", "Handler.java", 1070),
    StackFrame("android.os.Handler", "dispatchMessage", "Handler.java", 125),
    StackFrame("android.os.Looper", "dispatchMessage", "Looper.java", 333),
    StackFrame("android.os.Looper", "loopOnce", "Looper.java", 263),
    StackFrame("android.os.Looper", "loop", "Looper.java", 367),
    StackFrame("android.app.ActivityThread", "main", "ActivityThread.java", 9287),
)


def make_event(
    stack: StackTrace | None,
    *,
    kind: CrashKind = CrashKind.JAVA,
    error_type: str = "java.lang.RuntimeException",
    source: CrashSource = CrashSource.LOG_STREAM,
) -> CrashEvent:
    return CrashEvent(
        id="crash-1",
        kind=kind,
        package=PackageName("dev.bombarda.crashlab"),
        process="dev.bombarda.crashlab",
        pid=4950,
        occurred_at=NOW,
        error_type=error_type,
        source=source,
        stack=stack,
        raw_report="",
    )


def java_signature(*frames: StackFrame, namespaces: tuple[str, ...] = APP) -> CrashSignature:
    stack = StackTrace("java.lang.RuntimeException", "seq=1", frames)
    return signature_of(make_event(stack), namespaces)


class TestCrashSignature:
    def test_digest_ignores_precision(self) -> None:
        full = CrashSignature(CrashKind.JAVA, "E", ("a.b",), SignaturePrecision.FULL)
        partial = CrashSignature(CrashKind.JAVA, "E", ("a.b",), SignaturePrecision.PARTIAL)
        assert full.digest == partial.digest
        assert len(full.digest) == 64

    def test_digest_encoding_is_unambiguous(self) -> None:
        one = CrashSignature(CrashKind.JAVA, "E", ("a,b",), SignaturePrecision.FULL)
        two = CrashSignature(CrashKind.JAVA, "E", ("a", "b"), SignaturePrecision.FULL)
        assert one.digest != two.digest

    def test_digest_depends_on_kind(self) -> None:
        java = CrashSignature(CrashKind.JAVA, "E", (), SignaturePrecision.MINIMAL)
        non_fatal = CrashSignature(CrashKind.NON_FATAL, "E", (), SignaturePrecision.MINIMAL)
        assert java.digest != non_fatal.digest

    def test_needs_error_type(self) -> None:
        with pytest.raises(InvariantViolation, match="error type"):
            CrashSignature(CrashKind.JAVA, "", (), SignaturePrecision.MINIMAL)

    def test_at_most_five_frames(self) -> None:
        frames = tuple(f"a.f{i}" for i in range(MAX_SIGNATURE_FRAMES + 1))
        with pytest.raises(InvariantViolation, match="at most 5"):
            CrashSignature(CrashKind.JAVA, "E", frames, SignaturePrecision.FULL)

    def test_frames_are_not_empty(self) -> None:
        with pytest.raises(InvariantViolation, match="empty"):
            CrashSignature(CrashKind.JAVA, "E", ("",), SignaturePrecision.FULL)

    def test_minimal_has_no_frames(self) -> None:
        with pytest.raises(InvariantViolation, match="minimal"):
            CrashSignature(CrashKind.JAVA, "E", ("a.b",), SignaturePrecision.MINIMAL)

    def test_frames_need_more_than_minimal(self) -> None:
        with pytest.raises(InvariantViolation, match="minimal"):
            CrashSignature(CrashKind.JAVA, "E", (), SignaturePrecision.PARTIAL)


class TestJavaRules:
    def test_golden_java_crash(self) -> None:
        signature = java_signature(*JAVA_FRAMES)
        assert signature == CrashSignature(
            CrashKind.JAVA,
            "java.lang.RuntimeException",
            (
                "dev.bombarda.crashlab.MainActivity.handle$lambda",
                "dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda.run",
            ),
            SignaturePrecision.FULL,
        )

    def test_rule_1_signs_with_the_root_cause(self) -> None:
        root = StackTrace("java.lang.NullPointerException", None, JAVA_FRAMES[:2])
        wrapper = StackTrace(
            "java.lang.RuntimeException",
            "Unable to start activity",
            (StackFrame("android.app.ActivityThread", "performLaunchActivity"),),
            root,
        )
        signature = signature_of(make_event(wrapper), APP)
        assert signature.error_type == "java.lang.NullPointerException"
        assert signature.frames == java_signature(*JAVA_FRAMES[:2]).frames

    def test_rule_1_skips_a_cause_without_frames(self) -> None:
        # ApplicationErrorReport.CrashInfo keeps the deepest cause that has frames.
        empty = StackTrace("java.lang.IllegalStateException", None, ())
        middle = StackTrace("java.lang.NullPointerException", None, JAVA_FRAMES[:1], empty)
        outer = StackTrace("java.lang.RuntimeException", None, JAVA_FRAMES[2:3], middle)
        signature = signature_of(make_event(outer), APP)
        assert signature.error_type == "java.lang.NullPointerException"
        assert signature.frames == ("dev.bombarda.crashlab.MainActivity.handle$lambda",)

    def test_rule_1_without_any_frame_uses_the_outer_trace(self) -> None:
        cause = StackTrace("java.lang.IllegalStateException", None, ())
        outer = StackTrace("java.lang.RuntimeException", None, (), cause)
        signature = signature_of(make_event(outer), APP)
        assert signature == CrashSignature(
            CrashKind.JAVA, "java.lang.RuntimeException", (), SignaturePrecision.MINIMAL
        )

    def test_rule_2_drops_the_message(self) -> None:
        one = signature_of(make_event(StackTrace("E", "seq=1", JAVA_FRAMES)), APP)
        two = signature_of(make_event(StackTrace("E", "seq=2", JAVA_FRAMES)), APP)
        assert one == two

    def test_rule_3_keeps_five_application_frames(self) -> None:
        frames = tuple(StackFrame(f"dev.bombarda.crashlab.C{i}", "m") for i in range(7))
        signature = java_signature(StackFrame("android.os.Handler", "post"), *frames)
        assert signature.precision is SignaturePrecision.FULL
        assert signature.frames == tuple(f"dev.bombarda.crashlab.C{i}.m" for i in range(5))

    def test_rule_3_falls_back_to_the_top_five_frames(self) -> None:
        signature = java_signature(*JAVA_FRAMES, namespaces=("com.other",))
        assert signature.precision is SignaturePrecision.PARTIAL
        assert signature.frames == (
            "dev.bombarda.crashlab.MainActivity.handle$lambda",
            "dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda.run",
            "android.os.Handler.handleCallback",
            "android.os.Handler.dispatchMessage",
            "android.os.Looper.dispatchMessage",
        )

    @pytest.mark.parametrize(
        ("owner", "owned"),
        [
            ("dev.bombarda.crashlab", True),
            ("dev.bombarda.crashlab.MainActivity", True),
            ("dev.bombarda.crashlab$Inner", True),
            ("dev.bombarda.crashlabs.MainActivity", False),
            ("android.os.Handler", False),
        ],
    )
    def test_rule_3_namespace_boundary(self, owner: str, owned: bool) -> None:
        signature = java_signature(StackFrame(owner, "m"))
        assert (signature.precision is SignaturePrecision.FULL) is owned

    def test_rule_3_ignores_an_empty_namespace(self) -> None:
        signature = java_signature(*JAVA_FRAMES, namespaces=("",))
        assert signature.precision is SignaturePrecision.PARTIAL

    def test_rule_4_drops_file_and_line(self) -> None:
        moved = StackFrame("dev.bombarda.crashlab.MainActivity", "handle$lambda$0", "X.kt", 99)
        assert java_signature(moved) == java_signature(JAVA_FRAMES[0])

    def test_frame_without_symbol_is_its_owner(self) -> None:
        signature = java_signature(StackFrame("dev.bombarda.crashlab.Main", None))
        assert signature.frames == ("dev.bombarda.crashlab.Main",)

    def test_rule_7_strict_mode(self) -> None:
        # logcat/android16/logcat-caught-and-strictmode.log, DiskReadViolation
        stack = StackTrace(
            "android.os.strictmode.DiskReadViolation",
            None,
            (
                StackFrame("android.os.StrictMode$AndroidBlockGuardPolicy", "onReadFromDisk"),
                StackFrame("libcore.io.BlockGuardOs", "open", "BlockGuardOs.java", 269),
                StackFrame("java.io.FileInputStream", "<init>", "FileInputStream.java", 179),
                StackFrame("dev.bombarda.crashlab.MainActivity", "strictViolation", None, 60),
                StackFrame("dev.bombarda.crashlab.MainActivity", "handle$lambda$0", None, 43),
            ),
        )
        event = make_event(
            stack, kind=CrashKind.STRICT_MODE, error_type="android.os.strictmode.DiskReadViolation"
        )
        assert signature_of(event, APP) == CrashSignature(
            CrashKind.STRICT_MODE,
            "android.os.strictmode.DiskReadViolation",
            (
                "dev.bombarda.crashlab.MainActivity.strictViolation",
                "dev.bombarda.crashlab.MainActivity.handle$lambda",
            ),
            SignaturePrecision.FULL,
        )

    def test_stackless_crash_is_minimal(self) -> None:
        event = make_event(None, source=CrashSource.SYSTEM_EVENT)
        assert signature_of(event, APP) == CrashSignature(
            CrashKind.JAVA, "java.lang.RuntimeException", (), SignaturePrecision.MINIMAL
        )


class TestRewrites:
    @pytest.mark.parametrize(
        ("owner", "symbol", "expected"),
        [
            # D8 and R8 synthetic classes
            (
                "dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda3",
                "run",
                "dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda.run",
            ),
            (
                "dev.bombarda.crashlab.Api$$ExternalSyntheticApiModelOutline12",
                "m",
                "dev.bombarda.crashlab.Api$$ExternalSyntheticApiModelOutline.m",
            ),
            # old desugared lambdas
            (
                "dev.bombarda.crashlab.-$$Lambda$MainActivity$5PZQ6v5CQ3rT2m2Y_7E-k2pHCwXo",
                "onClick",
                "dev.bombarda.crashlab.-$$Lambda$MainActivity.onClick",
            ),
            (
                "dev.bombarda.crashlab.-$$Lambda$MainActivity$Inner$x1Y2z3",
                "run",
                "dev.bombarda.crashlab.-$$Lambda$MainActivity$Inner.run",
            ),
            # Retrolambda counters and hidden-class suffixes
            (
                "dev.bombarda.crashlab.Foo$$Lambda$12/0x0000000801234567",
                "run",
                "dev.bombarda.crashlab.Foo$$Lambda.run",
            ),
            ("dev.bombarda.crashlab.Foo$$Lambda$3", "run", "dev.bombarda.crashlab.Foo$$Lambda.run"),
            # Kotlin lambda suffixes
            (
                "dev.bombarda.crashlab.Main",
                "handle$lambda$0",
                "dev.bombarda.crashlab.Main.handle$lambda",
            ),
            (
                "dev.bombarda.crashlab.Main",
                "onCreate$lambda$1$0",
                "dev.bombarda.crashlab.Main.onCreate$lambda",
            ),
            (
                "dev.bombarda.crashlab.Main",
                "onCreate$lambda-1",
                "dev.bombarda.crashlab.Main.onCreate$lambda",
            ),
            # javac lambda methods
            (
                "dev.bombarda.crashlab.Main",
                "lambda$onCreate$0",
                "dev.bombarda.crashlab.Main.lambda$onCreate",
            ),
            (
                "dev.bombarda.crashlab.Main",
                "lambda$new$12",
                "dev.bombarda.crashlab.Main.lambda$new",
            ),
            # hexadecimal addresses
            (
                "dev.bombarda.crashlab.Proxy0x7f3a12",
                "invoke",
                "dev.bombarda.crashlab.Proxy0x.invoke",
            ),
            # kept: anonymous classes and nest-mate accessors (anr/android16/anr-trace.txt)
            ("dev.bombarda.crashlab.Main$1", "run", "dev.bombarda.crashlab.Main$1.run"),
            (
                "dev.bombarda.crashlab.Main",
                "-$$Nest$mhandleReceiver",
                "dev.bombarda.crashlab.Main.-$$Nest$mhandleReceiver",
            ),
            # kept: obfuscated names
            ("dev.bombarda.crashlab.a.b", "c", "dev.bombarda.crashlab.a.b.c"),
        ],
    )
    def test_rewrite(self, owner: str, symbol: str, expected: str) -> None:
        assert java_signature(StackFrame(owner, symbol)).frames == (expected,)

    def test_anonymous_classes_stay_apart(self) -> None:
        one = java_signature(StackFrame("dev.bombarda.crashlab.Main$1", "run"))
        two = java_signature(StackFrame("dev.bombarda.crashlab.Main$2", "run"))
        assert one.digest != two.digest


# logcat/android16/logcat-buffer-crash.log, backtrace of pid 5133 (JIT frames)
NATIVE_JIT = (
    StackFrame("/apex/com.android.runtime/lib64/bionic/libc.so", "kill+7", offset=0xDF117),
    StackFrame(
        "/apex/com.android.art/lib64/libjavacore.so",
        "Linux_kill(_JNIEnv*, _jobject*, int, int)+42",
        offset=0x254AA,
    ),
    StackFrame("/apex/com.android.art/javalib/core-libart.jar", "android.system.Os.kill+4"),
    StackFrame("<anonymous:7c6d6d225000>", "dev.bombarda.crashlab.MainActivity.handle$lambda$0+0"),
    StackFrame(
        "<anonymous:7c6d6d225000>",
        "dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda0.run+0",
    ),
    StackFrame("/system/framework/framework.jar", "android.os.Handler.handleCallback+0"),
)

# logcat/android10/logcat-buffer-crash.log, backtrace of pid 15753 (interpreted frames)
_DEX = (
    "[anon:dalvik-classes3.dex extracted in memory from "
    "/data/app/dev.bombarda.crashlab-IkPEjnLwk09jp27BBq9ItA==/base.apk!classes3.dex]"
)
NATIVE_INTERPRETED = (
    StackFrame("/apex/com.android.runtime/lib64/bionic/libc.so", "kill+7", offset=0xEC3B7),
    StackFrame("/apex/com.android.runtime/javalib/core-libart.jar", "android.system.Os.kill+4"),
    StackFrame(_DEX, "dev.bombarda.crashlab.MainActivity.handle$lambda$0"),
    StackFrame(_DEX, "dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda0.run"),
    StackFrame("/system/framework/framework.jar", "android.os.Handler.handleCallback+4"),
)


def native_signature(
    frames: tuple[StackFrame, ...],
    *,
    namespaces: tuple[str, ...] = APP,
    native_libraries: tuple[str, ...] = (),
) -> CrashSignature:
    event = make_event(
        StackTrace("SIGSEGV", None, frames), kind=CrashKind.NATIVE, error_type="SIGSEGV"
    )
    return signature_of(event, namespaces, native_libraries)


class TestNativeRules:
    def test_golden_native_crash(self) -> None:
        assert native_signature(NATIVE_JIT) == CrashSignature(
            CrashKind.NATIVE,
            "SIGSEGV",
            (
                "dev.bombarda.crashlab.MainActivity.handle$lambda",
                "dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda.run",
            ),
            SignaturePrecision.FULL,
        )

    def test_jit_and_interpreted_frames_sign_the_same(self) -> None:
        assert native_signature(NATIVE_JIT) == native_signature(NATIVE_INTERPRETED)

    def test_frames_of_the_system_use_the_library_name(self) -> None:
        signature = native_signature(NATIVE_JIT, namespaces=())
        assert signature.precision is SignaturePrecision.PARTIAL
        assert signature.frames == (
            "libc.so.kill",
            "libjavacore.so.Linux_kill(_JNIEnv*, _jobject*, int, int)",
            "core-libart.jar.android.system.Os.kill",
            "<anonymous>.dev.bombarda.crashlab.MainActivity.handle$lambda",
            "<anonymous>.dev.bombarda.crashlab.MainActivity$$ExternalSyntheticLambda.run",
        )

    def test_application_library_by_name(self) -> None:
        frames = (
            StackFrame("/apex/com.android.runtime/lib64/bionic/libc.so", "abort", offset=0x1),
            StackFrame(
                "/data/app/~~Xk2b==/dev.bombarda.crashlab-Q9w==/lib/x86_64/libcrashlab.so",
                "Java_dev_bombarda_crashlab_Native_crash+21",
                offset=0x6F0,
            ),
        )
        signature = native_signature(frames, native_libraries=("libcrashlab.so",))
        assert signature.precision is SignaturePrecision.FULL
        assert signature.frames == ("libcrashlab.so.Java_dev_bombarda_crashlab_Native_crash",)

    def test_install_path_does_not_change_the_signature(self) -> None:
        def frame(path: str) -> StackFrame:
            return StackFrame(f"/data/app/{path}/lib/x86_64/libcrashlab.so", "f", offset=0x6F0)

        one = native_signature((frame("~~A==/dev.bombarda.crashlab-B=="),))
        two = native_signature((frame("~~C==/dev.bombarda.crashlab-D=="),))
        assert one == two

    def test_frame_without_symbol_keeps_the_offset(self) -> None:
        frames = (StackFrame("/data/app/~~A==/x/lib/arm64/libcrashlab.so", None, offset=0x6F0),)
        signature = native_signature(frames, native_libraries=("libcrashlab.so",))
        assert signature.frames == ("libcrashlab.so+0x6f0",)

    def test_frame_without_symbol_or_offset_is_its_library(self) -> None:
        signature = native_signature((StackFrame("[vdso]", None),), namespaces=())
        assert signature.frames == ("[vdso]",)

    def test_native_symbol_outside_the_namespace_without_dot(self) -> None:
        signature = native_signature((StackFrame("libfoo.so", "crash+3"),))
        assert signature.frames == ("libfoo.so.crash",)

    def test_managed_symbol_without_class(self) -> None:
        signature = native_signature(
            (StackFrame("<anonymous:7c6d>", "dev+0"),), namespaces=("dev",)
        )
        assert signature.frames == ("dev",)


class TestAnrRule:
    def test_main_thread_frames(self) -> None:
        # anr/android16/anr-trace.txt, "main" thread
        stack = StackTrace(
            "broadcast",
            None,
            (
                StackFrame("java.lang.Thread", "sleep"),
                StackFrame("java.lang.Thread", "sleep0", "Thread.java", 681),
                StackFrame("dev.bombarda.crashlab.HangReceiver", "onReceive", None, 12),
                StackFrame("android.app.ActivityThread", "handleReceiver", None, 5301),
            ),
        )
        event = make_event(stack, kind=CrashKind.ANR, error_type="broadcast")
        assert signature_of(event, APP) == CrashSignature(
            CrashKind.ANR,
            "broadcast",
            ("dev.bombarda.crashlab.HangReceiver.onReceive",),
            SignaturePrecision.FULL,
        )

    def test_without_a_trace_is_minimal(self) -> None:
        event = make_event(None, kind=CrashKind.ANR, error_type="broadcast")
        assert signature_of(event, APP) == CrashSignature(
            CrashKind.ANR, "broadcast", (), SignaturePrecision.MINIMAL
        )
