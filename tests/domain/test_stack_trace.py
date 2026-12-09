# SPDX-License-Identifier: Apache-2.0
"""StackFrame and StackTrace."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.stack_trace import StackFrame, StackTrace


def test_a_frame_can_know_only_its_owner() -> None:
    frame = StackFrame("libdummy.so", None)

    assert (frame.file, frame.line, frame.offset) == (None, None, None)


def test_a_frame_accepts_the_first_line_and_offset() -> None:
    frame = StackFrame("com.example.Main", "onCreate", "Main.kt", line=1, offset=0)

    assert (frame.line, frame.offset) == (1, 0)


def test_a_frame_needs_an_owner() -> None:
    with pytest.raises(InvariantViolation):
        StackFrame("", "onCreate")


def test_line_numbers_start_at_one() -> None:
    with pytest.raises(InvariantViolation):
        StackFrame("a.B", None, line=0)


def test_offsets_are_not_negative() -> None:
    with pytest.raises(InvariantViolation):
        StackFrame("a.B", None, offset=-1)


def test_a_trace_needs_an_error_type() -> None:
    with pytest.raises(InvariantViolation):
        StackTrace("", None, ())


def test_a_trace_without_a_cause_is_its_own_root_cause() -> None:
    trace = StackTrace("SIGSEGV", None, ())

    assert trace.root_cause() is trace


@given(st.integers(1, 50))
def test_root_cause_is_the_deepest_element(depth: int) -> None:
    root = StackTrace("java.lang.NullPointerException", None, ())
    trace = root
    for _ in range(depth):
        trace = StackTrace("java.lang.RuntimeException", "wrapped", (), trace)

    assert trace.root_cause() is root
