# SPDX-License-Identifier: Apache-2.0
"""The UI stack heuristics (ADR-0047), each with its negative case."""

import pytest

from bombarda.domain.ui_stack import UiStack
from bombarda.infrastructure.platforms.android.stacks import (
    DexMark,
    StackSignals,
    detect_stacks,
    dex_marks,
)

VIEWS = UiStack.VIEWS


def signals(
    files: set[str] | None = None,
    libraries: set[str] | None = None,
    marks: set[DexMark] | None = None,
    activities: int = 1,
) -> StackSignals:
    return StackSignals(
        frozenset(files or ()), frozenset(libraries or ()), frozenset(marks or ()), activities
    )


@pytest.mark.parametrize(
    ("given", "stacks"),
    [
        (signals(), {VIEWS}),
        (signals(activities=0), {UiStack.UNKNOWN}),
        (signals(libraries={"libflutter.so", "libapp.so"}), {UiStack.FLUTTER}),
        (signals(files={"assets/flutter_assets/AssetManifest.json"}), {UiStack.FLUTTER}),
        (signals(files={"assets/flutter_assets"}), {VIEWS}),
        (signals(libraries={"libreactnativejni.so"}), {UiStack.REACT_NATIVE}),
        (signals(libraries={"libreactnative.so"}), {UiStack.REACT_NATIVE}),
        (signals(files={"assets/index.android.bundle"}), {UiStack.REACT_NATIVE}),
        (signals(marks={DexMark.REACT_NATIVE}), {UiStack.REACT_NATIVE}),
        (signals(libraries={"libhermes.so"}), {VIEWS}),
        (signals(files={"META-INF/androidx.compose.ui_ui.version"}), {UiStack.COMPOSE}),
        (signals(files={"META-INF/androidx.compose.ui_ui-graphics.version"}), {UiStack.COMPOSE}),
        (signals(files={"META-INF/androidx.compose.runtime_runtime.version"}), {VIEWS}),
        (signals(marks={DexMark.COMPOSE}), {UiStack.COMPOSE}),
        (signals(marks={DexMark.WEBVIEW}), {VIEWS, UiStack.WEBVIEW}),
        (signals(marks={DexMark.WEBVIEW}, activities=0), {UiStack.WEBVIEW}),
        (signals(libraries={"libunity.so", "libil2cpp.so"}), {UiStack.CUSTOM_DRAWN}),
        (signals(libraries={"libcocos2djs.so"}), {UiStack.CUSTOM_DRAWN}),
        (signals(libraries={"libgodot_android.so"}), {UiStack.CUSTOM_DRAWN}),
        (signals(libraries={"libgdx.so"}), {UiStack.CUSTOM_DRAWN}),
        (signals(libraries={"libUE4.so"}), {UiStack.CUSTOM_DRAWN}),
        (signals(libraries={"libcocos.so"}), {VIEWS}),
        (
            signals(libraries={"libflutter.so"}, marks={DexMark.WEBVIEW, DexMark.COMPOSE}),
            {UiStack.FLUTTER, UiStack.COMPOSE, UiStack.WEBVIEW},
        ),
    ],
)
def test_detects_the_stacks(given: StackSignals, stacks: set[UiStack]) -> None:
    assert detect_stacks(given) == stacks


def test_finds_the_marks_in_dex_strings() -> None:
    strings = [
        b"Lcom/facebook/react/ReactActivity;",
        b"Landroid/webkit/WebView;",
        b"Landroid/webkit/WebViewClient;",
        b"Landroidx/compose/runtime/Composer;",
        b"com/facebook/react/",
        b"",
    ]

    assert dex_marks(strings) == {DexMark.REACT_NATIVE, DexMark.WEBVIEW}
    assert dex_marks([b"Landroidx/compose/ui/platform/ComposeView;"]) == {DexMark.COMPOSE}
