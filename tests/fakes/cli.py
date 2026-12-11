# SPDX-License-Identifier: Apache-2.0
"""Fake platforms under the command line, so that no test of it reaches a device."""

from collections.abc import Callable
from functools import partial

import pytest

from bombarda import cli
from bombarda.cli import compose, compose_listing
from bombarda.domain.ports import PlatformFactory
from bombarda.infrastructure.platforms import PlatformSettings


def use_platform(
    monkeypatch: pytest.MonkeyPatch, make_factory: Callable[[PlatformSettings], PlatformFactory]
) -> None:
    """Make the commands assemble from `make_factory` instead of the Android platform."""
    platforms = {"android": make_factory}
    monkeypatch.setattr(cli, "compose", partial(compose, platforms=platforms))
    monkeypatch.setattr(cli, "compose_listing", partial(compose_listing, platforms))
