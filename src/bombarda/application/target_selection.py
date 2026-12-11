# SPDX-License-Identifier: Apache-2.0
"""The choice of what a session targets, when the user can be asked (ADR-0043).

How the question is asked and answered is the business of the chooser, which the command line
provides.
"""

from collections.abc import Sequence
from typing import Protocol

from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import BombardaError
from bombarda.domain.identity import DeviceId


class SelectionFailed(BombardaError):
    """No choice could be made."""


class TargetChooser(Protocol):
    """Asks the user. Its methods raise `SelectionFailed` when there is no answer."""

    async def choose_device(self, devices: Sequence[DeviceInfo]) -> DeviceId:
        """One of `devices`, which are several and ready."""
        ...
