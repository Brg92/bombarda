# SPDX-License-Identifier: Apache-2.0
"""Stack traces, of managed and native code."""

from dataclasses import dataclass

from bombarda.domain.errors import InvariantViolation


@dataclass(frozen=True)
class StackFrame:
    """One frame. `owner` is a class in managed code and a library in native code."""

    owner: str
    symbol: str | None
    file: str | None = None
    line: int | None = None
    offset: int | None = None  # native only

    def __post_init__(self) -> None:
        if not self.owner:
            raise InvariantViolation("a stack frame needs an owner")
        if self.line is not None and self.line < 1:
            raise InvariantViolation(f"a line number is at least 1, got {self.line}")
        if self.offset is not None and self.offset < 0:
            raise InvariantViolation(f"an offset cannot be negative, got {self.offset}")


@dataclass(frozen=True)
class StackTrace:
    """An error, its frames and the error that caused it.

    The chain of causes cannot be cyclic: a cause exists before the trace that holds it, and a
    trace never changes.
    """

    error_type: str  # exception class or signal name
    message: str | None
    frames: tuple[StackFrame, ...]
    cause: "StackTrace | None" = None

    def __post_init__(self) -> None:
        if not self.error_type:
            raise InvariantViolation("a stack trace needs an error type")

    def root_cause(self) -> "StackTrace":
        """Return the deepest element of the cause chain, which can be this trace."""
        trace = self
        while trace.cause is not None:
            trace = trace.cause
        return trace
