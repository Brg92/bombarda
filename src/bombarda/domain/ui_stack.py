# SPDX-License-Identifier: Apache-2.0
"""The UI technologies an app is built with."""

from enum import Enum


class UiStack(Enum):
    """A UI technology. An app can use several."""

    VIEWS = "views"
    COMPOSE = "compose"
    FLUTTER = "flutter"
    REACT_NATIVE = "react_native"
    WEBVIEW = "webview"
    CUSTOM_DRAWN = "custom_drawn"  # canvas and game engines: no useful tree (ADR-0016)
    UNKNOWN = "unknown"
