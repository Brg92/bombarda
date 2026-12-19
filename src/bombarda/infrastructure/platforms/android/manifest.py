# SPDX-License-Identifier: Apache-2.0
"""What one manifest declares: entry points, deep links and the fields of the app (ADR-0047).

The manifest is the tree that `xmltree.py` reads. Nothing here opens a file or starts a process.
"""

import itertools
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from bombarda.domain.app_metadata import EntryPoint
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentKind, ComponentName
from bombarda.infrastructure.platforms.android.xmltree import ValueKind, XmlElement

# Resource ids of the `android:` attributes that are read.
_NAME = 0x01010003
_PERMISSION = 0x01010006
_READ_PERMISSION = 0x01010007
_ENABLED = 0x0101000E
_DEBUGGABLE = 0x0101000F
_EXPORTED = 0x01010010
_SCHEME = 0x01010027
_HOST = 0x01010028
_PORT = 0x01010029
_PATH = 0x0101002A
_PATH_PREFIX = 0x0101002B
_PATH_PATTERN = 0x0101002C
_TARGET_ACTIVITY = 0x01010202
_MIN_SDK = 0x0101020C
_VERSION_CODE = 0x0101021B
_VERSION_NAME = 0x0101021C
_TARGET_SDK = 0x01010270
_VERSION_CODE_MAJOR = 0x01010576
_PATH_SUFFIX = 0x0101061E
_PATH_ADVANCED_PATTERN = 0x01010620

# The names of the attributes read here.
_READ = frozenset(
    {
        "name",
        "permission",
        "readPermission",
        "enabled",
        "debuggable",
        "exported",
        "scheme",
        "host",
        "port",
        "path",
        "pathPrefix",
        "pathPattern",
        "pathSuffix",
        "pathAdvancedPattern",
        "targetActivity",
        "minSdkVersion",
        "targetSdkVersion",
        "versionCode",
        "versionCodeMajor",
        "versionName",
    }
)

_COMPONENTS = {
    "activity": ComponentKind.ACTIVITY,
    "activity-alias": ComponentKind.ACTIVITY,
    "service": ComponentKind.SERVICE,
    "receiver": ComponentKind.RECEIVER,
    "provider": ComponentKind.PROVIDER,
}
_USES_PERMISSION = ("uses-permission", "uses-permission-sdk-23", "uses-permission-sdk-m")
# How each kind of path is written after the authority.
_PATHS = (
    ("path", _PATH, "{}"),
    ("pathPrefix", _PATH_PREFIX, "{}*"),
    ("pathSuffix", _PATH_SUFFIX, "*{}"),
    ("pathPattern", _PATH_PATTERN, "{}"),
    ("pathAdvancedPattern", _PATH_ADVANCED_PATTERN, "{}"),
)
# Up to this target API level a provider is exported unless it says otherwise.
_LAST_LEVEL_WITH_EXPORTED_PROVIDERS = 16
# `Build.VERSION_CODES.CUR_DEVELOPMENT`: the level of a preview codename.
_PREVIEW_LEVEL = 10000
_LARGEST_HALF = 2**32 - 1
_MAIN = "android.intent.action.MAIN"
_LAUNCHER = "android.intent.category.LAUNCHER"
# Packages of libraries whose classes are never the app's own code.
_LIBRARY_PREFIXES = (
    "android.",
    "androidx.",
    "com.android.",
    "com.google.android.",
    "com.google.firebase.",
    "com.facebook.react.",
    "io.flutter.",
    "kotlin.",
    "kotlinx.",
    "java.",
    "javax.",
)


class ManifestError(ValueError):
    """The manifest cannot be described."""


@dataclass(frozen=True)
class DeclaredManifest:
    """What one file of an app declares in its manifest."""

    package: str
    split: str | None
    version_name: str | None
    version_code: int
    debuggable: bool
    permissions: frozenset[str]
    entry_points: tuple[EntryPoint, ...]
    activities: int
    application_class: str | None
    launchers: tuple[str, ...]  # the classes of the launcher activities
    dropped: tuple[str, ...] = field(default=())  # values that could not be resolved


def string_references(root: XmlElement) -> frozenset[int]:
    """The resources that the attributes read here refer to, which `dump resources` resolves."""
    found: set[int] = set()
    stack = [root]
    while stack:
        element = stack.pop()
        stack.extend(element.children)
        for attribute in element.attributes:
            if (
                attribute.kind is ValueKind.REFERENCE
                and attribute.value.startswith("@0x")
                and attribute.name in _READ
            ):
                try:
                    found.add(int(attribute.value[1:], 16))
                except ValueError:
                    continue
    return frozenset(found)


def target_api_level(root: XmlElement) -> int:
    """`targetSdkVersion`, else `minSdkVersion`, else 1."""
    for uses_sdk in root.elements("uses-sdk"):
        for name, resource_id in (("targetSdkVersion", _TARGET_SDK), ("minSdkVersion", _MIN_SDK)):
            attribute = uses_sdk.attribute(name, resource_id)
            if attribute is None:
                continue
            if attribute.kind is ValueKind.STRING and not attribute.value.isdigit():
                return _PREVIEW_LEVEL
            try:
                return max(1, int(attribute.value, 0))
            except ValueError as error:
                raise ManifestError(f"invalid {name}: {attribute.value!r}") from error
    return 1


def read_manifest(
    root: XmlElement, resources: Mapping[int, str], target_level: int
) -> DeclaredManifest:
    """Describe one manifest. `target_level` is the one of the base, which splits inherit."""
    if root.name != "manifest":
        raise ManifestError(f"the root element is {root.name!r}, not manifest")
    values = _Values(resources)
    package = values.text(root, "package")
    if package is None:
        raise ManifestError("it names no package")
    try:
        app = PackageName(package)
    except InvariantViolation as error:
        raise ManifestError(str(error)) from error
    applications = list(root.elements("application"))
    if len(applications) > 1:
        raise ManifestError("it has more than one application element")
    application = applications[0] if applications else XmlElement("application", 0)
    entry_points: list[EntryPoint] = []
    launchers: list[str] = []
    activities = 0
    app_enabled = values.flag(application, "enabled", _ENABLED) is not False
    app_permission = values.text(application, "permission", _PERMISSION)
    for element in application.children:
        kind = _COMPONENTS.get(element.name)
        if kind is None:
            continue
        class_name = _class_name(values.text(element, "name", _NAME), package, element)
        enabled = app_enabled and values.flag(element, "enabled", _ENABLED) is not False
        filters = list(element.elements("intent-filter"))
        exported = values.flag(element, "exported", _EXPORTED)
        if exported is None:
            exported = (
                target_level <= _LAST_LEVEL_WITH_EXPORTED_PROVIDERS
                if kind is ComponentKind.PROVIDER
                else bool(filters)
            )
        permission = values.text(element, "permission", _PERMISSION)
        if permission is None and kind is ComponentKind.PROVIDER:
            permission = values.text(element, "readPermission", _READ_PERMISSION)
        try:
            component = ComponentName(app, class_name, kind)
        except InvariantViolation as error:
            raise ManifestError(str(error)) from error
        entry_points.append(
            EntryPoint(
                component=component,
                exported=exported and enabled,
                actions=_first_seen(
                    action
                    for intent_filter in filters
                    for action in values.names(intent_filter, "action")
                ),
                deep_links=tuple(
                    sorted({link for f in filters for link in _deep_links(f, values)})
                ),
                permission=permission or app_permission,
            )
        )
        if kind is ComponentKind.ACTIVITY:
            activities += 1
            if enabled and any(_is_launcher(f, values) for f in filters):
                target = values.text(element, "targetActivity", _TARGET_ACTIVITY)
                is_alias = element.name == "activity-alias" and target
                launchers.append(_class_name(target, package, element) if is_alias else class_name)
    application_class = values.text(application, "name", _NAME)
    return DeclaredManifest(
        package=package,
        split=values.text(root, "split"),
        version_name=values.text(root, "versionName", _VERSION_NAME),
        version_code=_version_code(root, values),
        debuggable=values.flag(application, "debuggable", _DEBUGGABLE) is True,
        permissions=frozenset(
            name
            for element_name in _USES_PERMISSION
            for element in root.elements(element_name)
            if (name := values.text(element, "name", _NAME))
        ),
        entry_points=tuple(entry_points),
        activities=activities,
        application_class=(
            _class_name(application_class, package, application) if application_class else None
        ),
        launchers=tuple(launchers),
        dropped=tuple(values.dropped),
    )


def code_namespaces(package: str, classes: Iterable[str]) -> tuple[str, ...]:
    """The package, and the packages of these classes that are not known libraries.

    A package inside another one of the list is left out.
    """
    candidates = {package}
    for class_name in classes:
        owner = class_name.rpartition(".")[0]
        if owner and not (owner + ".").startswith(_LIBRARY_PREFIXES):
            candidates.add(owner)
    return tuple(
        sorted(
            name
            for name in candidates
            if not any(name.startswith(other + ".") for other in candidates)
        )
    )


class _Values:
    """Attribute values, with references resolved; what cannot be resolved is noted."""

    def __init__(self, resources: Mapping[int, str]) -> None:
        self._resources = resources
        self.dropped: list[str] = []

    def text(self, element: XmlElement, name: str, resource_id: int | None = None) -> str | None:
        attribute = element.attribute(name, resource_id)
        if attribute is None:
            return None
        if attribute.kind in (ValueKind.STRING, ValueKind.LITERAL):
            return attribute.value
        if attribute.kind is ValueKind.REFERENCE:
            try:
                return self._resources[int(attribute.value[1:], 16)]
            except (KeyError, ValueError):
                pass
        self.dropped.append(f"{element.name} {name}={attribute.value} (line {element.line})")
        return None

    def flag(self, element: XmlElement, name: str, resource_id: int) -> bool | None:
        value = self.text(element, name, resource_id)
        if value is None:
            return None
        if value in ("true", "false"):
            return value == "true"
        self.dropped.append(f"{element.name} {name}={value} (line {element.line})")
        return None

    def names(self, element: XmlElement, child: str) -> Iterable[str]:
        for item in element.elements(child):
            if name := self.text(item, "name", _NAME):
                yield name


def _class_name(name: str | None, package: str, element: XmlElement) -> str:
    if not name:
        raise ManifestError(f"the {element.name} of line {element.line} has no name")
    if name.startswith("."):
        return package + name
    if "." not in name:
        return f"{package}.{name}"
    return name


def _first_seen(items: Iterable[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def _is_launcher(intent_filter: XmlElement, values: _Values) -> bool:
    return _MAIN in values.names(intent_filter, "action") and _LAUNCHER in values.names(
        intent_filter, "category"
    )


def _deep_links(intent_filter: XmlElement, values: _Values) -> set[str]:
    """Each scheme with each authority and each path of one filter, as Android combines them."""
    data = list(intent_filter.elements("data"))
    schemes = {s for item in data if (s := values.text(item, "scheme", _SCHEME))}
    authorities: set[str] = set()
    paths: set[str] = set()
    for item in data:
        if host := values.text(item, "host", _HOST):
            port = values.text(item, "port", _PORT)
            authorities.add(f"{host}:{port}" if port else host)
        for name, resource_id, template in _PATHS:
            if (path := values.text(item, name, resource_id)) is not None:
                paths.add(template.format(path))
    links: set[str] = set()
    for scheme in schemes:
        if not authorities:
            links.add(f"{scheme}:")
            continue
        for authority, path in itertools.product(authorities, paths or {""}):
            links.add(f"{scheme}://{authority}{path}")
    return links


def _version_code(root: XmlElement, values: _Values) -> int:
    # Without the attribute the platform installs the app with version code 0.
    code = values.text(root, "versionCode", _VERSION_CODE) or "0"
    major = values.text(root, "versionCodeMajor", _VERSION_CODE_MAJOR) or "0"
    return (_half(major) << 32) | _half(code)


def _half(value: str) -> int:
    try:
        number = int(value, 0)
    except ValueError:
        number = -1
    if not 0 <= number <= _LARGEST_HALF:
        raise ManifestError(f"invalid version code: {value!r}")
    return number
