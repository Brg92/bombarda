# SPDX-License-Identifier: Apache-2.0
"""The state of one session."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.device import DeviceInfo
from bombarda.domain.identity import SessionId
from bombarda.domain.secret import Placeholder, Secret
from bombarda.domain.session_config import SessionConfig


@dataclass
class SessionContext:
    """All the state of one session, injected where it is needed (ADR-0012).

    It is the one mutable aggregate of the domain: it holds immutable values and is changed
    only from the event loop. It grows with the slices (ADR-0029): the command history and
    the crash groups arrive in M3, the navigation graph and the current screen in M4.

    `app` is known after `BOOTSTRAP`. `active_elapsed` is the active time spent so far.
    """

    id: SessionId
    config: SessionConfig
    device: DeviceInfo
    secrets: Mapping[Placeholder, Secret]
    app: AppMetadata | None = None
    active_elapsed: timedelta = timedelta()
