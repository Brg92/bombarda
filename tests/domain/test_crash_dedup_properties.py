# SPDX-License-Identifier: Apache-2.0
"""Properties of crash deduplication (ADR-0048)."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from random import Random

from hypothesis import assume, given
from hypothesis import strategies as st

from bombarda.domain.crash import CrashEvent, CrashKind, CrashSource
from bombarda.domain.crash_facts import CrashFacts, TriggerClass
from bombarda.domain.crash_group import (
    STACKLESS_MERGE_WINDOW,
    CrashGroup,
    CrashOccurrence,
    add_occurrence,
    group_crashes,
)
from bombarda.domain.crash_signature import (
    MAX_SIGNATURE_FRAMES,
    CrashSignature,
    SignaturePrecision,
    signature_of,
)
from bombarda.domain.identity import PackageName
from bombarda.domain.stack_trace import StackFrame, StackTrace

APP = "dev.bombarda.crashlab"
T0 = datetime(2026, 12, 8, 17, 38, 35, tzinfo=UTC)

_CLASS = st.from_regex(r"[A-Z][A-Za-z]{0,8}", fullmatch=True)
_METHOD = st.from_regex(r"[a-z][A-Za-z]{0,8}", fullmatch=True)
_ERROR = st.from_regex(r"java\.lang\.[A-Z][A-Za-z]{0,12}Exception", fullmatch=True)
_DECORATION = st.sampled_from(["plain", "synthetic", "hidden", "javac", "kotlin"])
_KIND = st.sampled_from([CrashKind.JAVA, CrashKind.NON_FATAL, CrashKind.STRICT_MODE])


@dataclass(frozen=True)
class FrameShape:
    """A frame before its counters, file, line and addresses are chosen."""

    package: str
    cls: str
    method: str
    decoration: str


@st.composite
def frame_shapes(draw: st.DrawFn, package: str | None = None) -> FrameShape:
    chosen = package or draw(st.sampled_from([APP, "android.os", "java.lang"]))
    return FrameShape(chosen, draw(_CLASS), draw(_METHOD), draw(_DECORATION))


@dataclass(frozen=True)
class Noise:
    """What may change between two occurrences of the same crash."""

    counter: int
    address: int
    line: int | None
    file: str | None


_NOISE = st.builds(
    Noise,
    st.integers(0, 999),
    st.integers(1, 2**48),
    st.none() | st.integers(1, 9999),
    st.none() | st.from_regex(r"[A-Z][a-z]{0,8}\.(kt|java)", fullmatch=True),
)


def render(shape: FrameShape, noise: Noise) -> StackFrame:
    owner, symbol = f"{shape.package}.{shape.cls}", shape.method
    if shape.decoration == "synthetic":
        owner = f"{owner}$$ExternalSyntheticLambda{noise.counter}"
    elif shape.decoration == "hidden":
        owner = f"{owner}$$Lambda${noise.counter}/0x{noise.address:x}"
    elif shape.decoration == "javac":
        symbol = f"lambda${symbol}${noise.counter}"
    elif shape.decoration == "kotlin":
        symbol = f"{symbol}$lambda${noise.counter}"
    return StackFrame(owner, symbol, noise.file, noise.line)


def event_of(
    stack: StackTrace | None,
    *,
    kind: CrashKind = CrashKind.JAVA,
    event_id: str = "crash-1",
    pid: int = 100,
    seconds: float = 0,
    package: str = APP,
    process: str = APP,
) -> CrashEvent:
    return CrashEvent(
        id=event_id,
        kind=kind,
        package=PackageName(package),
        process=process,
        pid=pid,
        occurred_at=T0 + timedelta(seconds=seconds),
        error_type=stack.error_type if stack else "java.lang.RuntimeException",
        source=CrashSource.LOG_STREAM if stack else CrashSource.SYSTEM_EVENT,
        stack=stack,
        raw_report="",
    )


_SHAPES = st.lists(frame_shapes(), min_size=1, max_size=10)


@given(
    _SHAPES,
    _ERROR,
    _KIND,
    st.lists(_NOISE, min_size=10, max_size=10),
    st.lists(_NOISE, min_size=10, max_size=10),
    st.text(),
    st.text(),
    st.integers(1, 2**15),
    st.floats(0, 86400),
    st.from_regex(r"dev\.bombarda\.crashlab(:[a-z]{1,8})?", fullmatch=True),
)
def test_the_same_crash_signs_the_same(
    shapes: list[FrameShape],
    error: str,
    kind: CrashKind,
    noise_one: list[Noise],
    noise_two: list[Noise],
    message_one: str,
    message_two: str,
    pid: int,
    seconds: float,
    process: str,
) -> None:
    one = StackTrace(error, message_one, tuple(map(render, shapes, noise_one)))
    two = StackTrace(error, message_two, tuple(map(render, shapes, noise_two)))
    first = signature_of(event_of(one, kind=kind), (APP,))
    second = signature_of(
        event_of(two, kind=kind, event_id="crash-2", pid=pid, seconds=seconds, process=process),
        (APP,),
    )
    assert first.digest == second.digest


@given(
    st.lists(frame_shapes(APP), min_size=1, max_size=4),
    _METHOD,
    _ERROR,
    _NOISE,
)
def test_another_top_application_frame_signs_differently(
    shapes: list[FrameShape], method: str, error: str, noise: Noise
) -> None:
    assume(method != shapes[0].method)
    changed = [replace(shapes[0], method=method), *shapes[1:]]
    one = StackTrace(error, None, tuple(render(s, noise) for s in shapes))
    two = StackTrace(error, None, tuple(render(s, noise) for s in changed))
    assert signature_of(event_of(one), (APP,)).digest != signature_of(event_of(two), (APP,)).digest


@given(_SHAPES, _ERROR, _ERROR, _KIND, _KIND, _NOISE)
def test_error_type_and_kind_are_part_of_identity(
    shapes: list[FrameShape],
    error_one: str,
    error_two: str,
    kind_one: CrashKind,
    kind_two: CrashKind,
    noise: Noise,
) -> None:
    assume((error_one, kind_one) != (error_two, kind_two))
    frames = tuple(render(s, noise) for s in shapes)
    one = signature_of(event_of(StackTrace(error_one, None, frames), kind=kind_one), (APP,))
    two = signature_of(event_of(StackTrace(error_two, None, frames), kind=kind_two), (APP,))
    assert one.digest != two.digest


@given(
    _SHAPES,
    _ERROR,
    st.lists(st.tuples(_ERROR, _SHAPES, st.text()), max_size=4),
    _NOISE,
)
def test_wrappers_do_not_change_the_signature(
    shapes: list[FrameShape],
    error: str,
    wrappers: list[tuple[str, list[FrameShape], str]],
    noise: Noise,
) -> None:
    root = StackTrace(error, None, tuple(render(s, noise) for s in shapes))
    wrapped = root
    for wrapper_error, wrapper_shapes, message in wrappers:
        frames = tuple(render(s, noise) for s in wrapper_shapes)
        wrapped = StackTrace(wrapper_error, message, frames, wrapped)
    signed_root = signature_of(event_of(root), (APP,))
    assert signature_of(event_of(wrapped), (APP,)) == signed_root


@given(
    st.lists(frame_shapes(), max_size=12),
    _ERROR,
    st.lists(st.sampled_from([APP, "android", "java.lang", "com.other"]), max_size=3),
    _NOISE,
)
def test_signature_shape(
    shapes: list[FrameShape], error: str, namespaces: list[str], noise: Noise
) -> None:
    stack = StackTrace(error, None, tuple(render(s, noise) for s in shapes))
    signature = signature_of(event_of(stack), namespaces)
    assert len(signature.frames) <= MAX_SIGNATURE_FRAMES
    assert (signature.precision is SignaturePrecision.MINIMAL) == (not signature.frames)
    for precision in SignaturePrecision:
        if (precision is SignaturePrecision.MINIMAL) == (not signature.frames):
            assert replace(signature, precision=precision).digest == signature.digest


# Grouping: a small pool of signatures, so that digests collide and stackless crashes match.
_POOL_FRAMES: tuple[tuple[str, ...], ...] = ((), ("x.f",), ("x.g",), ("x.f", "x.h"))
_POOL_ERRORS = ("java.lang.NullPointerException", "java.lang.IllegalStateException")
_POOL_PACKAGES = (APP, "com.example.other")


@st.composite
def occurrence_sets(draw: st.DrawFn) -> list[CrashOccurrence]:
    count = draw(st.integers(0, 14))
    result: list[CrashOccurrence] = []
    for index in range(count):
        frames = draw(st.sampled_from(_POOL_FRAMES))
        error = draw(st.sampled_from(_POOL_ERRORS))
        kind = draw(st.sampled_from([CrashKind.JAVA, CrashKind.NON_FATAL]))
        stack = StackTrace(error, None, ()) if frames else None
        event = replace(
            event_of(
                stack,
                kind=kind,
                event_id=f"crash-{index}",
                seconds=draw(st.integers(0, 120)),
                package=draw(st.sampled_from(_POOL_PACKAGES)),
            ),
            error_type=error,
        )
        precision = SignaturePrecision.FULL if frames else SignaturePrecision.MINIMAL
        signature = CrashSignature(kind, error, frames, precision)
        facts = CrashFacts(TriggerClass.UNKNOWN, during_startup=False, in_crash_loop=False)
        result.append(CrashOccurrence(event, signature, facts, (), False))
    return result


def partition(groups: tuple[CrashGroup, ...]) -> list[tuple[str, list[str]]]:
    return [(g.signature.digest, [o.event.id for o in g.occurrences]) for g in groups]


@given(occurrence_sets(), st.randoms(use_true_random=False))
def test_grouping_keeps_every_occurrence_in_any_order(
    occurrences: list[CrashOccurrence], random: Random
) -> None:
    groups = group_crashes(occurrences)
    held = sorted(o.event.id for g in groups for o in g.occurrences)
    assert held == sorted(o.event.id for o in occurrences)
    shuffled = list(occurrences)
    random.shuffle(shuffled)
    assert partition(group_crashes(shuffled)) == partition(groups)


@given(occurrence_sets())
def test_incremental_grouping_equals_the_batch(occurrences: list[CrashOccurrence]) -> None:
    groups: tuple[CrashGroup, ...] = ()
    for occurrence in occurrences:
        groups = add_occurrence(groups, occurrence)
    assert partition(groups) == partition(group_crashes(occurrences))


def _matching_traced_digests(
    stackless: CrashOccurrence, occurrences: list[CrashOccurrence]
) -> set[str]:
    return {
        o.signature.digest
        for o in occurrences
        if not o.is_stackless
        and o.event.package == stackless.event.package
        and o.signature.kind is stackless.signature.kind
        and o.signature.error_type == stackless.signature.error_type
        and abs(o.event.occurred_at - stackless.event.occurred_at) <= STACKLESS_MERGE_WINDOW
    }


@given(occurrence_sets())
def test_stackless_merges_only_with_one_traced_group_in_the_window(
    occurrences: list[CrashOccurrence],
) -> None:
    for group in group_crashes(occurrences):
        for occurrence in group.occurrences:
            if not occurrence.is_stackless:
                continue
            matches = _matching_traced_digests(occurrence, occurrences)
            if group.signature.precision is SignaturePrecision.MINIMAL:
                assert len(matches) != 1
            else:
                assert matches == {group.signature.digest}
