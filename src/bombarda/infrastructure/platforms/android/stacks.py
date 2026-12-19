# SPDX-License-Identifier: Apache-2.0
"""The UI stacks of an app, from what it packages (ADR-0047).

Pure rules over the names of the files of every zip of the app, its native libraries, a few marks
found in its DEX string tables and the number of activities it declares. An app can have several
stacks; `UNKNOWN` is given only when no rule applies.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from enum import Enum

from bombarda.domain.ui_stack import UiStack


class DexMark(Enum):
    """A type found in a DEX string table that says something about the UI."""

    REACT_NATIVE = b"Lcom/facebook/react/"
    COMPOSE = b"Landroidx/compose/ui/"
    WEBVIEW = b"Landroid/webkit/WebView;"


@dataclass(frozen=True)
class StackSignals:
    files: frozenset[str]  # the names of the entries of every zip
    native_libraries: frozenset[str]  # file names, without the ABI
    dex_marks: frozenset[DexMark]
    activities: int


_REACT_NATIVE_LIBRARIES = frozenset({"libreactnativejni.so", "libreactnative.so"})
_ENGINE_LIBRARIES = frozenset(
    {"libunity.so", "libgdx.so", "libgodot_android.so", "libUE4.so", "libUnreal.so"}
)
_ENGINE_PREFIXES = ("libcocos2d",)
# Stacks that draw the whole UI themselves, or that replace the views.
_NOT_VIEWS = frozenset(
    {UiStack.FLUTTER, UiStack.REACT_NATIVE, UiStack.CUSTOM_DRAWN, UiStack.COMPOSE}
)


def dex_marks(strings: Iterable[bytes]) -> frozenset[DexMark]:
    """The marks that these strings of a DEX table hold."""
    found: set[DexMark] = set()
    for string in strings:
        if string.startswith(b"L"):
            found.update(mark for mark in DexMark if string.startswith(mark.value))
    return frozenset(found)


def detect_stacks(signals: StackSignals) -> frozenset[UiStack]:
    """Every stack the signals show, or `UNKNOWN`."""
    libraries, files, marks = signals.native_libraries, signals.files, signals.dex_marks
    stacks: set[UiStack] = set()
    if "libflutter.so" in libraries or any(f.startswith("assets/flutter_assets/") for f in files):
        stacks.add(UiStack.FLUTTER)
    if (
        libraries & _REACT_NATIVE_LIBRARIES
        or "assets/index.android.bundle" in files
        or DexMark.REACT_NATIVE in marks
    ):
        stacks.add(UiStack.REACT_NATIVE)
    if DexMark.COMPOSE in marks or any(
        f.startswith("META-INF/androidx.compose.ui") and f.endswith(".version") for f in files
    ):
        stacks.add(UiStack.COMPOSE)
    if DexMark.WEBVIEW in marks:
        stacks.add(UiStack.WEBVIEW)
    if libraries & _ENGINE_LIBRARIES or any(
        library.startswith(_ENGINE_PREFIXES) for library in libraries
    ):
        stacks.add(UiStack.CUSTOM_DRAWN)
    if signals.activities and not stacks & _NOT_VIEWS:
        stacks.add(UiStack.VIEWS)
    return frozenset(stacks or {UiStack.UNKNOWN})
