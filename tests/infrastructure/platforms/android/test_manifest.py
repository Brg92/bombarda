# SPDX-License-Identifier: Apache-2.0
"""What a manifest declares (ADR-0047).

The `mapper-*` outputs were recorded with aapt2 2.20 (build-tools 36.1.0) from the hand-written
manifests in `manifests/`, linked with `aapt2 link` against the platform android-36.
"""

from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.app_metadata import EntryPoint
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import ComponentKind, ComponentName
from bombarda.infrastructure.platforms.android.manifest import (
    ManifestError,
    code_namespaces,
    read_manifest,
    string_references,
    target_api_level,
)
from bombarda.infrastructure.platforms.android.resources import default_values
from bombarda.infrastructure.platforms.android.xmltree import (
    ANDROID_NAMESPACE,
    ValueKind,
    XmlAttribute,
    XmlElement,
    parse_xmltree,
)

OUTPUTS = Path(__file__).parent / "aapt2_outputs"
MAPPER = PackageName("com.example.mapper")
ACTIVITY = ComponentKind.ACTIVITY
APP_PERMISSION = "com.example.mapper.APP_PERMISSION"

_IDS = {
    "name": 0x01010003,
    "permission": 0x01010006,
    "readPermission": 0x01010007,
    "enabled": 0x0101000E,
    "debuggable": 0x0101000F,
    "exported": 0x01010010,
    "scheme": 0x01010027,
    "host": 0x01010028,
    "port": 0x01010029,
    "path": 0x0101002A,
    "pathPrefix": 0x0101002B,
    "targetActivity": 0x01010202,
    "minSdkVersion": 0x0101020C,
    "versionCode": 0x0101021B,
    "versionName": 0x0101021C,
    "targetSdkVersion": 0x01010270,
    "versionCodeMajor": 0x01010576,
}


def recorded(name: str) -> XmlElement:
    return parse_xmltree((OUTPUTS / f"{name}.txt").read_text(encoding="utf-8"))


def resources() -> dict[int, str]:
    return default_values((OUTPUTS / "mapper-components-resources.txt").read_text("utf-8"))


def attr(name: str, value: str, kind: ValueKind = ValueKind.STRING) -> XmlAttribute:
    """An `android:` attribute with its resource id, or a plain one."""
    if name in _IDS:
        return XmlAttribute(ANDROID_NAMESPACE, name, _IDS[name], value, kind)
    return XmlAttribute(None, name, None, value, kind)


def el(name: str, *items: XmlAttribute | XmlElement) -> XmlElement:
    attributes = tuple(item for item in items if isinstance(item, XmlAttribute))
    children = tuple(item for item in items if isinstance(item, XmlElement))
    return XmlElement(name, 1, attributes, children)


def manifest(*items: XmlAttribute | XmlElement, package: str = "com.example.app") -> XmlElement:
    return el("manifest", attr("package", package), attr("versionCode", "1"), *items)


def entry(class_name: str, kind: ComponentKind = ACTIVITY, **fields: Any) -> EntryPoint:
    return EntryPoint(ComponentName(MAPPER, class_name, kind), **fields)


def test_reads_every_component_of_the_hand_written_manifest() -> None:
    declared = read_manifest(recorded("mapper-components"), resources(), 30)

    links = [
        f"{scheme}://{authority}{path}"
        for scheme in ("https", "mapper")
        for authority in ("example.com", "m.example.com:8080")
        for path in ("*.html", "/a/[0-9]+", "/i/.*", "/item", "/items/*")
    ]
    assert declared.entry_points == (
        entry(
            "com.example.code.MainActivity",
            exported=True,
            actions=("android.intent.action.MAIN",),
            permission=APP_PERMISSION,
        ),
        entry(
            "com.example.mapper.ItemActivity",
            exported=True,
            actions=("android.intent.action.VIEW", "com.example.mapper.OPEN"),
            deep_links=tuple(sorted([*links, "tel:"])),
            permission=APP_PERMISSION,
        ),
        entry("com.example.mapper.Hidden", exported=False, permission=APP_PERMISSION),
        entry("com.example.mapper.Flagged", exported=True, permission=APP_PERMISSION),
        entry("com.example.mapper.Shortcut", exported=False, permission=APP_PERMISSION),
        entry(
            "com.example.mapper.SyncService",
            ComponentKind.SERVICE,
            exported=True,
            actions=("com.example.mapper.SYNC_NOW",),
            permission="com.example.mapper.SYNC",
        ),
        entry(
            "com.example.mapper.LocalService",
            ComponentKind.SERVICE,
            exported=False,
            permission=APP_PERMISSION,
        ),
        entry(
            "com.example.mapper.BootReceiver",
            ComponentKind.RECEIVER,
            exported=True,
            actions=("android.intent.action.BOOT_COMPLETED",),
            permission=APP_PERMISSION,
        ),
        entry(
            "com.example.mapper.DataProvider",
            ComponentKind.PROVIDER,
            exported=False,
            permission="com.example.mapper.READ",
        ),
        entry(
            "com.google.firebase.iid.FirebaseInstanceIdReceiver",
            ComponentKind.RECEIVER,
            exported=True,
            permission=APP_PERMISSION,
        ),
    )


def test_reads_the_fields_of_the_hand_written_manifest() -> None:
    root = recorded("mapper-components")
    declared = read_manifest(root, resources(), target_api_level(root))

    assert target_api_level(root) == 30
    assert declared.package == "com.example.mapper"
    assert declared.split is None
    assert declared.version_name == "2.1"
    assert declared.version_code == 42
    assert declared.debuggable is True
    assert declared.permissions == {
        "android.permission.INTERNET",
        "android.permission.CAMERA",
        "android.permission.READ_CONTACTS",
    }
    assert declared.activities == 5
    assert declared.application_class == "com.example.code.MapperApp"
    assert declared.launchers == ("com.example.code.MainActivity",)
    assert declared.dropped == ()


def test_drops_what_cannot_be_resolved_without_the_resources() -> None:
    declared = read_manifest(recorded("mapper-components"), {}, 30)

    assert declared.version_name is None
    item = declared.entry_points[1]
    assert not any("m.example.com" in link for link in item.deep_links)
    assert "https://example.com/item" in item.deep_links
    assert declared.entry_points[3].exported is False  # no filter: the default
    assert len(declared.dropped) == 3


def test_finds_the_references_that_the_read_attributes_make() -> None:
    assert string_references(recorded("mapper-components")) == {
        0x7F010000,
        0x7F020000,
        0x7F020001,
    }
    # The install test app refers to a resource in a meta-data value only.
    assert string_references(recorded("universal")) == frozenset()


def test_reads_components_exported_by_default_from_target_31() -> None:
    root = recorded("mapper-target31")
    declared = read_manifest(root, {}, target_api_level(root))

    # The platform refuses this APK; it is read as it is.
    main, files = declared.entry_points
    assert main.exported is True
    assert main.component.class_name == "com.example.strict.Main"
    assert files.exported is False


def test_exports_a_provider_up_to_target_16() -> None:
    root = recorded("mapper-legacy")
    declared = read_manifest(root, {}, target_api_level(root))

    assert target_api_level(root) == 9  # no targetSdkVersion: the minimum
    provider, activity = declared.entry_points
    assert provider.exported is True
    assert activity.exported is False


def test_reads_a_feature_split() -> None:
    declared = read_manifest(recorded("mapper-feature"), {}, 30)

    assert declared.split == "feature"
    assert declared.permissions == {"android.permission.VIBRATE"}
    assert declared.entry_points == (
        entry(
            "com.example.feature.FeatureActivity",
            exported=True,
            actions=("android.intent.action.VIEW",),
            deep_links=("mapper://feature",),
        ),
    )


def test_a_disabled_application_exports_nothing() -> None:
    root = manifest(
        el("application", attr("enabled", "false", ValueKind.LITERAL), _activity(".A", "true"))
    )

    assert read_manifest(root, {}, 36).entry_points[0].exported is False


def _activity(name: str, exported: str | None = None, *items: XmlElement) -> XmlElement:
    attributes = [attr("name", name)]
    if exported is not None:
        attributes.append(attr("exported", exported, ValueKind.LITERAL))
    return el("activity", *attributes, *items)


def _launcher() -> XmlElement:
    return el(
        "intent-filter",
        el("action", attr("name", "android.intent.action.MAIN")),
        el("category", attr("name", "android.intent.category.LAUNCHER")),
    )


def test_a_launcher_alias_names_its_target() -> None:
    alias = el(
        "activity-alias",
        attr("name", ".Alias"),
        attr("targetActivity", "com.example.code.Main"),
        _launcher(),
    )
    disabled = el("activity", attr("name", ".Off"), attr("enabled", "false"), _launcher())
    plain = el("activity", attr("name", "Plain"), _launcher())

    declared = read_manifest(manifest(el("application", alias, disabled, plain)), {}, 36)

    assert declared.launchers == ("com.example.code.Main", "com.example.app.Plain")


@pytest.mark.parametrize(
    ("uses_sdk", "level"),
    [
        (None, 1),
        (el("uses-sdk"), 1),
        (el("uses-sdk", attr("minSdkVersion", "21", ValueKind.LITERAL)), 21),
        (el("uses-sdk", attr("targetSdkVersion", "Baklava")), 10000),
        (el("uses-sdk", attr("targetSdkVersion", "34")), 34),
        (el("uses-sdk", attr("targetSdkVersion", "0", ValueKind.LITERAL)), 1),
    ],
)
def test_reads_the_target_api_level(uses_sdk: XmlElement | None, level: int) -> None:
    root = manifest() if uses_sdk is None else manifest(uses_sdk)

    assert target_api_level(root) == level


def test_refuses_a_target_api_level_that_is_not_a_number() -> None:
    root = manifest(el("uses-sdk", attr("targetSdkVersion", "1.5", ValueKind.LITERAL)))

    with pytest.raises(ManifestError, match="targetSdkVersion"):
        target_api_level(root)


def test_a_missing_version_code_is_0_as_on_the_platform() -> None:
    root = el("manifest", attr("package", "a.b"))

    assert read_manifest(root, {}, 36).version_code == 0


def test_reads_a_long_version_code() -> None:
    root = manifest(attr("versionCodeMajor", "1", ValueKind.LITERAL))

    assert read_manifest(root, {}, 36).version_code == (1 << 32) | 1


@pytest.mark.parametrize(
    ("root", "reason"),
    [
        (el("application"), "not manifest"),
        (el("manifest", attr("versionCode", "1")), "no package"),
        (el("manifest", attr("package", "x"), attr("versionCode", "1")), "package"),
        (el("manifest", attr("package", "a.b"), attr("versionCode", "-1")), "version code"),
        (el("manifest", attr("package", "a.b"), attr("versionCode", "x")), "version code"),
        (manifest(el("application"), el("application")), "more than one application"),
        (manifest(el("application", el("service"))), "has no name"),
        (manifest(el("application", el("service", attr("name", "a..b")))), "qualified"),
    ],
)
def test_refuses_a_manifest_it_cannot_describe(root: XmlElement, reason: str) -> None:
    with pytest.raises(ManifestError, match=reason):
        read_manifest(root, {}, 36)


def test_drops_a_value_that_is_neither_a_boolean_nor_resolvable() -> None:
    activity = el(
        "activity",
        attr("name", ".A"),
        attr("exported", "maybe"),
        attr("permission", "?0x7f010000", ValueKind.ATTRIBUTE),
    )

    declared = read_manifest(manifest(el("application", activity)), {}, 36)

    assert declared.entry_points[0].exported is False
    assert declared.entry_points[0].permission is None
    assert len(declared.dropped) == 2


def test_a_manifest_without_application_declares_no_entry_point() -> None:
    declared = read_manifest(manifest(el("uses-permission")), {}, 36)

    assert declared.entry_points == ()
    assert declared.permissions == frozenset()
    assert declared.application_class is None


def _view(*data: XmlElement) -> XmlElement:
    return manifest(el("application", _activity(".A", "true", el("intent-filter", *data))))


def _links(root: XmlElement) -> tuple[str, ...]:
    return read_manifest(root, {}, 36).entry_points[0].deep_links


def test_ignores_a_port_without_a_host_and_a_filter_without_a_scheme() -> None:
    assert _links(_view(el("data", attr("scheme", "app")), el("data", attr("port", "1")))) == (
        "app:",
    )
    assert _links(_view(el("data", attr("host", "example.com")))) == ()


_DATA = [
    el("data", attr("scheme", "https")),
    el("data", attr("scheme", "app"), attr("host", "a.example")),
    el("data", attr("host", "b.example"), attr("port", "8443")),
    el("data", attr("path", "/x")),
    el("data", attr("pathPrefix", "/y/")),
]


@given(st.permutations(_DATA))
def test_the_deep_links_do_not_depend_on_the_order_of_the_data(data: list[XmlElement]) -> None:
    assert _links(_view(*data)) == _links(_view(*_DATA))
    assert len(_links(_view(*data))) == 2 * 2 * 2


def test_the_code_namespaces_leave_out_libraries_and_nested_packages() -> None:
    assert code_namespaces(
        "com.example.app",
        [
            "com.example.app.ui.Main",
            "com.example.code.App",
            "androidx.multidex.MultiDexApplication",
            "io.flutter.app.FlutterApplication",
            "Bare",
        ],
    ) == ("com.example.app", "com.example.code")


def test_reads_the_install_test_app() -> None:
    declared = read_manifest(recorded("universal"), {}, 36)

    (main,) = declared.entry_points  # the meta-data elements are not components
    assert main.component.class_name == "dev.bombarda.testapp.MainActivity"
    assert main.actions == ("android.intent.action.MAIN",)
    assert declared.launchers == ("dev.bombarda.testapp.MainActivity",)


def test_skips_actions_without_a_name_and_references_that_are_not_ids() -> None:
    activity = el(
        "activity",
        attr("name", ".A"),
        attr("permission", "@0xnope", ValueKind.REFERENCE),
        el("intent-filter", el("action"), el("action", attr("name", "go"))),
    )
    root = manifest(el("application", activity))

    assert string_references(root) == frozenset()
    assert read_manifest(root, {}, 36).entry_points[0].actions == ("go",)
