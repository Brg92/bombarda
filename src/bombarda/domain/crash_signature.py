# SPDX-License-Identifier: Apache-2.0
"""Crash signatures: what makes two crashes the same crash (ADR-0048)."""

import hashlib
import json
import re
from collections.abc import Collection
from dataclasses import dataclass
from enum import Enum

from bombarda.domain.crash import CrashEvent, CrashKind
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.stack_trace import StackFrame, StackTrace

MAX_SIGNATURE_FRAMES = 5


class SignaturePrecision(Enum):
    FULL = "full"  # error type and application frames
    PARTIAL = "partial"  # error type and framework frames only
    MINIMAL = "minimal"  # no frames available


@dataclass(frozen=True)
class CrashSignature:
    """The normalized identity of a crash.

    `frames` are normalized `owner.symbol` strings, at most five. `precision` is `MINIMAL`
    if and only if there are no frames, and it is not part of the identity: two signatures
    are the same crash when their digests are equal.
    """

    kind: CrashKind
    error_type: str
    frames: tuple[str, ...]
    precision: SignaturePrecision

    def __post_init__(self) -> None:
        if not self.error_type:
            raise InvariantViolation("a crash signature needs an error type")
        if len(self.frames) > MAX_SIGNATURE_FRAMES:
            raise InvariantViolation(
                f"a crash signature has at most {MAX_SIGNATURE_FRAMES} frames, "
                f"got {len(self.frames)}"
            )
        if any(not frame for frame in self.frames):
            raise InvariantViolation("a crash signature frame cannot be empty")
        if (self.precision is SignaturePrecision.MINIMAL) != (not self.frames):
            raise InvariantViolation("a crash signature is minimal if and only if it has no frames")

    @property
    def digest(self) -> str:
        """SHA-256, in hexadecimal, of the kind, the error type and the frames."""
        identity = [self.kind.value, self.error_type, list(self.frames)]
        encoded = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
        return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


# Rewrites of managed names, applied in this order (ADR-0048 b).
_SYNTHETIC_CLASS = re.compile(r"\$\$ExternalSynthetic([A-Za-z]+?)\d+")
_DESUGARED_LAMBDA = re.compile(r"(-\$\$Lambda\$.+)\$[A-Za-z0-9_-]+$")
_RETROLAMBDA = re.compile(r"(?<!-)\$\$Lambda(?:\$\d+)?(?:/0x[0-9a-fA-F]+)?")
_KOTLIN_LAMBDA = re.compile(r"\$lambda(?:\$\d+)+|\$lambda-\d+")
_JAVAC_LAMBDA = re.compile(r"^lambda\$([^$]+)\$\d+$")
_HEX_ADDRESS = re.compile(r"0x[0-9a-fA-F]+")
_SYMBOL_OFFSET = re.compile(r"\+\d+$")
_ANONYMOUS_MAPPING = re.compile(r"^<anonymous:[0-9a-fA-F]+>$")


def _rewrite(name: str) -> str:
    name = _SYNTHETIC_CLASS.sub(r"$$ExternalSynthetic\1", name)
    name = _DESUGARED_LAMBDA.sub(r"\1", name)
    name = _RETROLAMBDA.sub("$$Lambda", name)
    name = _KOTLIN_LAMBDA.sub("$lambda", name)
    return _HEX_ADDRESS.sub("0x", name)


def _rewrite_symbol(symbol: str) -> str:
    return _rewrite(_JAVAC_LAMBDA.sub(r"lambda$\1", symbol))


def _in_namespaces(name: str, namespaces: Collection[str]) -> bool:
    return any(
        name == namespace or name.startswith((f"{namespace}.", f"{namespace}$"))
        for namespace in namespaces
        if namespace
    )


def _managed_frame(frame: StackFrame, namespaces: Collection[str]) -> tuple[str, bool]:
    owner = _rewrite(frame.owner)
    text = f"{owner}.{_rewrite_symbol(frame.symbol)}" if frame.symbol else owner
    return text, _in_namespaces(frame.owner, namespaces)


def _library_name(owner: str) -> str:
    if _ANONYMOUS_MAPPING.match(owner):
        return "<anonymous>"
    if "/" in owner:
        owner = owner.rsplit("/", 1)[1].removesuffix("]")
    return _HEX_ADDRESS.sub("0x", owner)


def _managed_method(symbol: str) -> str:
    owner, dot, method = symbol.rpartition(".")
    if not dot:
        return _rewrite_symbol(symbol)
    return f"{_rewrite(owner)}.{_rewrite_symbol(method)}"


def _native_frame(
    frame: StackFrame, namespaces: Collection[str], native_libraries: Collection[str]
) -> tuple[str, bool]:
    symbol = _SYMBOL_OFFSET.sub("", frame.symbol) if frame.symbol else ""
    if symbol and _in_namespaces(symbol, namespaces):
        # A managed method of the app inside a native backtrace: its library is a JIT
        # mapping or a dex file, and only the method identifies the code.
        return _managed_method(symbol), True
    library = _library_name(frame.owner)
    if symbol:
        text = f"{library}.{_rewrite(symbol)}"
    elif frame.offset is not None:
        text = f"{library}+0x{frame.offset:x}"
    else:
        text = library
    return text, library in native_libraries


def _signing_trace(stack: StackTrace) -> StackTrace:
    """The deepest trace that has frames, else the outer one (`CrashInfo` in AOSP)."""
    signing = stack
    trace = stack
    while trace.cause is not None:
        trace = trace.cause
        if trace.frames:
            signing = trace
    return signing


def signature_of(
    event: CrashEvent,
    app_namespaces: Collection[str],
    native_libraries: Collection[str] = (),
) -> CrashSignature:
    """Sign a crash by the rules of ADR-0048.

    `app_namespaces` are the code prefixes of the application and `native_libraries` the
    file names of its native libraries (`AppMetadata.namespaces` and `native_libraries`).
    """
    if event.stack is None:
        return CrashSignature(event.kind, event.error_type, (), SignaturePrecision.MINIMAL)
    trace = _signing_trace(event.stack)
    if event.kind is CrashKind.NATIVE:
        rendered = [
            _native_frame(frame, app_namespaces, native_libraries) for frame in trace.frames
        ]
    else:
        rendered = [_managed_frame(frame, app_namespaces) for frame in trace.frames]
    application = tuple(text for text, owned in rendered if owned)
    if application:
        frames, precision = application, SignaturePrecision.FULL
    elif rendered:
        frames, precision = tuple(text for text, _ in rendered), SignaturePrecision.PARTIAL
    else:
        frames, precision = (), SignaturePrecision.MINIMAL
    return CrashSignature(event.kind, trace.error_type, frames[:MAX_SIGNATURE_FRAMES], precision)
