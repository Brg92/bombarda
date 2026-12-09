# SPDX-License-Identifier: Apache-2.0
"""SessionContext."""

import dataclasses
from datetime import timedelta

from bombarda.domain.app_metadata import AppMetadata
from bombarda.domain.device import DeviceInfo, DeviceKind, DeviceLink
from bombarda.domain.identity import DeviceId, PackageName, SessionId
from bombarda.domain.secret import Placeholder, Secret
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import IntensityProfile, NavigationMode, SessionConfig
from bombarda.domain.session_context import SessionContext
from bombarda.domain.ui_stack import UiStack

CONFIG = SessionConfig(IntensityProfile.LIGHT, NavigationMode.BLIND, timedelta(minutes=3), Seed(1))
DEVICE = DeviceInfo(
    DeviceId("emulator-5554"), DeviceKind.VIRTUAL, DeviceLink.LOCAL, "sdk", 34, False, ("x86_64",)
)
APP = AppMetadata(
    PackageName("com.example.app"),
    "1.0",
    1,
    34,
    True,
    (),
    (),
    frozenset({UiStack.VIEWS}),
    (),
    ("com.example",),
)
SECRETS = {Placeholder.PASSWORD: Secret("correct horse")}


def make_context() -> SessionContext:
    return SessionContext(SessionId("session-1"), CONFIG, DEVICE, SECRETS)


def test_it_holds_the_fields_whose_types_exist() -> None:
    names = [field.name for field in dataclasses.fields(SessionContext)]

    assert names == ["id", "config", "device", "secrets", "app", "active_elapsed"]


def test_a_new_session_has_no_app_and_no_active_time() -> None:
    context = make_context()

    assert context.id == SessionId("session-1")
    assert (context.config, context.device, context.secrets) == (CONFIG, DEVICE, SECRETS)
    assert context.app is None
    assert context.active_elapsed == timedelta()


def test_the_app_and_the_active_time_change_during_the_session() -> None:
    context = make_context()

    context.app = APP
    context.active_elapsed += timedelta(seconds=5)

    assert context.app == APP
    assert context.active_elapsed == timedelta(seconds=5)


def test_it_never_shows_a_secret_value() -> None:
    assert "correct horse" not in repr(make_context())
