# SPDX-License-Identifier: Apache-2.0
"""The adapters of each platform, and what every one of them is made with."""

from dataclasses import dataclass

# Set on the log record of a device that a driver leaves out because it is not ready, so that a
# command whose answer lists that device does not say it twice (ADR-0042).
NOT_READY_RECORD = "not_ready_device"


@dataclass(frozen=True)
class PlatformSettings:
    """What the user chose that the adapters of a platform are made with (ADR-0038)."""

    virtual_device: str | None = None  # the one to start; the platform chooses when `None`
