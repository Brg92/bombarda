# SPDX-License-Identifier: Apache-2.0
"""Text helpers shared by every layer: standard library only (ADR-0005)."""


def one_line(text: str) -> str:
    """Escape what would break a message over lines or cannot be printed, as in a path.

    A character that `str.isprintable` rejects (a line break, an escape sequence, NUL, a lone
    surrogate, a bidirectional override, `\\u2028`) is written as its escape, so outside data
    can neither move the cursor nor forge a second line.
    """
    return "".join(
        character if character.isprintable() else character.encode("unicode_escape").decode()
        for character in text
    )
