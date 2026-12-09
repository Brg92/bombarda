# SPDX-License-Identifier: Apache-2.0
"""UiStack."""

from bombarda.domain.ui_stack import UiStack


def test_ui_stacks() -> None:
    assert [stack.value for stack in UiStack] == [
        "views",
        "compose",
        "flutter",
        "react_native",
        "webview",
        "custom_drawn",
        "unknown",
    ]
