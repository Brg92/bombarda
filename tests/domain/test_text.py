# SPDX-License-Identifier: Apache-2.0
import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.text import one_line


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("plain text", "plain text"),
        ("a\nb", "a\\nb"),
        ("a\rb", "a\\rb"),
        ("\x1b[2J", "\\x1b[2J"),
        ("nul\x00", "nul\\x00"),
        ("a\u2028b", "a\\u2028b"),
        ("a\u202eb", "a\\u202eb"),
        ("caf\u00e9 \u65e5\u672c", "caf\u00e9 \u65e5\u672c"),
    ],
)
def test_escapes_what_cannot_be_printed(text: str, expected: str) -> None:
    assert one_line(text) == expected


def test_escapes_a_lone_surrogate_from_a_path_that_is_not_utf8() -> None:
    assert one_line("a\udcffb") == "a\\udcffb"


@given(st.text())
def test_the_result_is_printable_and_encodes_to_utf8(text: str) -> None:
    result = one_line(text)
    assert result.isprintable()
    result.encode("utf-8")


@given(st.text())
def test_printable_text_is_left_alone(text: str) -> None:
    if text.isprintable():
        assert one_line(text) == text
