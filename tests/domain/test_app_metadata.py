# SPDX-License-Identifier: Apache-2.0
"""EntryPoint and AppMetadata."""

import pytest

from bombarda.domain.app_metadata import AppMetadata, EntryPoint
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentKind, ComponentName
from bombarda.domain.ui_stack import UiStack

PACKAGE = PackageName("com.example.app")


def entry_point(
    class_name: str = "com.example.app.MainActivity",
    *,
    package: PackageName = PACKAGE,
    kind: ComponentKind = ComponentKind.ACTIVITY,
) -> EntryPoint:
    return EntryPoint(ComponentName(package, class_name, kind), exported=True)


def make_app(
    *,
    version_code: int = 1,
    target_api_level: int = 36,
    entry_points: tuple[EntryPoint, ...] = (),
    ui_stacks: frozenset[UiStack] = frozenset({UiStack.UNKNOWN}),
) -> AppMetadata:
    return AppMetadata(
        package=PACKAGE,
        version_name=None,
        version_code=version_code,
        target_api_level=target_api_level,
        debuggable=True,
        entry_points=entry_points,
        permissions=(),
        ui_stacks=ui_stacks,
        native_libraries=(),
        namespaces=("com.example.app",),
    )


def test_an_entry_point_needs_only_a_component_and_its_visibility() -> None:
    entry = entry_point()

    assert (entry.actions, entry.deep_links, entry.permission) == ((), (), None)


def test_no_destination_is_declared_by_default() -> None:
    assert make_app().declared_destinations == ()


def test_the_version_code_is_not_negative() -> None:
    assert make_app(version_code=0).version_code == 0
    with pytest.raises(InvariantViolation):
        make_app(version_code=-1)


def test_the_target_api_level_is_at_least_one() -> None:
    assert make_app(target_api_level=1).target_api_level == 1
    with pytest.raises(InvariantViolation):
        make_app(target_api_level=0)


def test_ui_stacks_are_never_empty() -> None:
    hybrid = frozenset({UiStack.VIEWS, UiStack.WEBVIEW})

    assert make_app(ui_stacks=hybrid).ui_stacks == hybrid
    with pytest.raises(InvariantViolation):
        make_app(ui_stacks=frozenset())


def test_entry_points_have_distinct_components() -> None:
    entries = (
        entry_point("com.example.app.MainActivity"),
        entry_point("com.example.app.OtherActivity"),
    )

    assert make_app(entry_points=entries).entry_points == entries
    with pytest.raises(InvariantViolation):
        make_app(entry_points=(*entries, entry_point("com.example.app.MainActivity")))


def test_a_component_class_may_live_outside_the_package_namespace() -> None:
    entry = entry_point("org.library.SharedActivity")

    assert make_app(entry_points=(entry,)).entry_points == (entry,)


def test_entry_points_belong_to_the_package() -> None:
    foreign = entry_point(package=PackageName("com.example.other"))

    with pytest.raises(InvariantViolation):
        make_app(entry_points=(entry_point(), foreign))
