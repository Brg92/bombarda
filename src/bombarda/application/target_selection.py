# SPDX-License-Identifier: Apache-2.0
"""The choice of what a session targets, when the user can be asked (ADR-0043).

How the question is asked and answered is the business of the chooser, which the command line
provides.
"""

from collections.abc import Sequence
from typing import Protocol

from bombarda.domain.device import DeviceInfo
from bombarda.domain.errors import BombardaError, PortError
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.ports import DeviceDriver


class SelectionFailed(BombardaError):
    """No choice could be made."""


class TargetChooser(Protocol):
    """Asks the user. Its methods raise `SelectionFailed` when there is no answer."""

    async def choose_device(self, devices: Sequence[DeviceInfo]) -> DeviceId:
        """One of `devices`, which are several and ready."""
        ...

    async def choose_app(self, device: DeviceId, apps: Sequence[InstalledApp]) -> PackageName:
        """The package of one of `apps`, the third-party apps of `device`, sorted by it."""
        ...


async def select_app(driver: DeviceDriver, device: DeviceId, chooser: TargetChooser) -> PackageName:
    """Let the user choose a third-party app of `device`.

    Raise `SelectionFailed` when there is none to offer: only `--apk` can name a target then.
    """
    try:
        apps = await driver.list_apps(device)
    except PortError as error:
        raise SelectionFailed(
            f"the apps of {device.value} cannot be read: {error}; pass --apk to install one"
        ) from error
    if not apps:
        raise SelectionFailed(f"{device.value} has no third-party apps: pass --apk to install one")
    return await chooser.choose_app(device, sorted(apps, key=lambda app: app.package.value))
