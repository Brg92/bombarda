# SPDX-License-Identifier: Apache-2.0
"""What static analysis knows about an application."""

from dataclasses import dataclass

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentName
from bombarda.domain.ui_stack import UiStack


@dataclass(frozen=True)
class EntryPoint:
    """A component that can be called with an intent.

    `deep_links` are URI patterns, such as `dummy://item/{id}`. `permission` is the one a
    caller needs.
    """

    component: ComponentName
    exported: bool
    actions: tuple[str, ...] = ()
    deep_links: tuple[str, ...] = ()
    permission: str | None = None


@dataclass(frozen=True)
class AppMetadata:
    """The application under test.

    `ui_stacks` holds `UiStack.UNKNOWN` when none was detected. `namespaces` are the code
    prefixes that make a stack frame owned by the application.
    """

    package: PackageName
    version_name: str | None
    version_code: int
    target_api_level: int
    debuggable: bool
    entry_points: tuple[EntryPoint, ...]
    permissions: tuple[str, ...]
    ui_stacks: frozenset[UiStack]
    native_libraries: tuple[str, ...]
    namespaces: tuple[str, ...]
    declared_destinations: tuple[str, ...] = ()  # from declarative navigation graphs

    def __post_init__(self) -> None:
        if self.version_code < 0:
            raise InvariantViolation(f"a version code cannot be negative, got {self.version_code}")
        if self.target_api_level < 1:
            raise InvariantViolation(f"an API level is at least 1, got {self.target_api_level}")
        if not self.ui_stacks:
            raise InvariantViolation("an app has at least one UI stack, UNKNOWN if undetected")
        components: set[ComponentName] = set()
        for entry_point in self.entry_points:
            component = entry_point.component
            if component.package != self.package:
                raise InvariantViolation(
                    f"{component.class_name} belongs to {component.package.value}, "
                    f"not to {self.package.value}"
                )
            if component in components:
                raise InvariantViolation(f"{component.class_name} is listed twice")
            components.add(component)
