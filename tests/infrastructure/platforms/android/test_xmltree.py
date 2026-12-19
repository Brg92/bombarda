# SPDX-License-Identifier: Apache-2.0
"""Reading the output of `aapt2 dump xmltree` (aapt2 2.20, build-tools 36.1.0)."""

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.infrastructure.platforms.android.xmltree import (
    ANDROID_NAMESPACE,
    MalformedXmlTree,
    ValueKind,
    XmlAttribute,
    XmlElement,
    parse_xmltree,
)

OUTPUTS = Path(__file__).parent / "aapt2_outputs"


def recorded(name: str) -> XmlElement:
    return parse_xmltree((OUTPUTS / f"{name}.txt").read_text(encoding="utf-8"))


def android(name: str, resource_id: int, value: str, kind: ValueKind) -> XmlAttribute:
    return XmlAttribute(ANDROID_NAMESPACE, name, resource_id, value, kind)


def test_reads_the_manifest_of_the_install_test_app() -> None:
    root = recorded("universal")

    assert root.name == "manifest"
    assert root.line == 3
    assert root.attributes[0] == android("versionCode", 0x0101021B, "1", ValueKind.LITERAL)
    assert root.attribute("package") == XmlAttribute(
        None, "package", None, "dev.bombarda.testapp", ValueKind.STRING
    )
    assert [child.name for child in root.children] == ["uses-sdk", "application"]
    (application,) = root.elements("application")
    (activity,) = application.elements("activity")
    assert activity.attribute("name", 0x01010003) == android(
        "name", 0x01010003, ".MainActivity", ValueKind.STRING
    )
    (intent_filter,) = activity.elements("intent-filter")
    assert [child.name for child in intent_filter.children] == ["action", "category"]
    splits = list(application.elements("meta-data"))[1]
    assert splits.attribute("resource", 0x01010025) == android(
        "resource", 0x01010025, "@0x7f030000", ValueKind.REFERENCE
    )


def test_reads_a_string_over_several_lines() -> None:
    root = recorded("multiline-values")

    version = root.attribute("versionName", 0x0101021C)
    assert version is not None
    assert version.value == 'a\n        A: split="x" (Raw: "x")\n          E: application'
    assert root.attribute("split") is None
    assert [child.name for child in root.children] == ["application"]


def test_reads_every_element_of_the_hand_written_manifest() -> None:
    root = recorded("mapper-components")
    (application,) = root.elements("application")

    names = [child.name for child in application.children]
    assert names == [
        *["activity"] * 4,
        "activity-alias",
        "service",
        "service",
        "receiver",
        "provider",
        "receiver",
    ]


def test_finds_an_android_attribute_by_name_when_it_has_no_resource_id() -> None:
    element = XmlElement(
        "activity", 1, (XmlAttribute(ANDROID_NAMESPACE, "name", None, ".A", ValueKind.STRING),)
    )

    assert element.attribute("name", 0x01010003) is not None
    assert element.attribute("name") is None  # an attribute without a namespace is another one


def test_matches_a_resource_id_before_the_name() -> None:
    renamed = XmlAttribute(ANDROID_NAMESPACE, "x", 0x01010003, ".A", ValueKind.STRING)
    other = XmlAttribute(ANDROID_NAMESPACE, "name", 0x01010010, "true", ValueKind.LITERAL)
    element = XmlElement("activity", 1, (other, renamed))

    assert element.attribute("name", 0x01010003) is renamed


def test_reads_theme_attributes_and_text() -> None:
    output = (
        "N: android=http://schemas.android.com/apk/res/android (line=1)\n"
        "  E: manifest (line=1)\n"
        "    A: http://schemas.android.com/apk/res/android:theme(0x01010000)=?0x7f010001\n"
        "      T: 'some\ntext'\n"
        "      E: application (line=2)"  # no final line break
    )

    root = parse_xmltree(output)

    assert root.attributes[0].kind is ValueKind.ATTRIBUTE
    assert [child.name for child in root.children] == ["application"]


def test_leaves_out_the_raw_copy_of_a_literal() -> None:
    # As printed for a proto APK of bundletool, and by tools that keep the raw text.
    output = (
        "E: manifest (line=1)\n"
        '  A: http://schemas.android.com/apk/res/android:versionCode(0x0101021b)=1 (Raw: "1")\n'
    )

    (version,) = parse_xmltree(output).attributes
    assert (version.value, version.kind) == ("1", ValueKind.LITERAL)


def test_reads_a_namespace_declared_on_a_child() -> None:
    output = (
        "E: manifest (line=1)\n"
        "    N: tools=http://schemas.android.com/tools (line=2)\n"
        "      E: application (line=2)\n"
        '        A: http://schemas.android.com/tools:node="merge" (Raw: "merge")\n'
        "    E: uses-sdk (line=3)\n"
    )

    root = parse_xmltree(output)

    assert [child.name for child in root.children] == ["application", "uses-sdk"]
    assert root.children[0].attributes[0].namespace == "http://schemas.android.com/tools"


@pytest.mark.parametrize(
    "output",
    [
        "",
        "nonsense\n",
        "E: manifest\n",
        'A: package="x"\n',
        'E: manifest (line=1)\n  A: package="x" (Raw: "y")\n',
        "E: manifest (line=1)\nE: manifest (line=2)\n",
        'E: manifest (line=1)\n      A: package="x"\n',
        'E: manifest (line=1)\n    E: a (line=2)\n  A: package="x"\n',
        "N: android\n",
        "E: manifest (line=1)\n  T: unquoted\n",
        "E: manifest (line=1)\n  A: =1\n",
    ],
)
def test_refuses_output_it_does_not_understand(output: str) -> None:
    with pytest.raises(MalformedXmlTree):
        parse_xmltree(output)


# A small printer of the format, to check that what it prints is read back.

_NAMES = st.from_regex(r"[a-z][a-z-]{0,8}", fullmatch=True)
_STRINGS = st.text(
    st.characters(blacklist_categories=("Cs",), blacklist_characters="\r"), max_size=12
)


@st.composite
def _attributes(draw: st.DrawFn) -> XmlAttribute:
    namespace = draw(st.sampled_from([None, ANDROID_NAMESPACE]))
    resource_id = draw(st.none() | st.integers(0x01010000, 0x0101FFFF))
    kind = draw(st.sampled_from(ValueKind))
    match kind:
        case ValueKind.STRING:
            value = draw(_STRINGS)
        case ValueKind.REFERENCE:
            value = f"@0x{draw(st.integers(0x7F000000, 0x7FFFFFFF)):08x}"
        case ValueKind.ATTRIBUTE:
            value = f"?0x{draw(st.integers(0x7F000000, 0x7FFFFFFF)):08x}"
        case ValueKind.LITERAL:
            value = draw(st.sampled_from(["true", "false", "0", "36", "0x10", "1.5"]))
    return XmlAttribute(namespace, draw(_NAMES), resource_id, value, kind)


@st.composite
def _elements(draw: st.DrawFn, depth: int) -> XmlElement:
    children: list[XmlElement] = (
        [] if depth == 0 else draw(st.lists(_elements(depth - 1), max_size=3))
    )
    return XmlElement(
        draw(_NAMES),
        draw(st.integers(0, 999)),
        tuple(draw(st.lists(_attributes(), max_size=3))),
        tuple(children),
    )


def _print(element: XmlElement, indent: int) -> str:
    pad = " " * indent
    text = f"{pad}E: {element.name} (line={element.line})\n"
    for attribute in element.attributes:
        name = f"{attribute.namespace}:" if attribute.namespace else ""
        name += attribute.name
        if attribute.resource_id is not None:
            name += f"(0x{attribute.resource_id:08x})"
        if attribute.kind is ValueKind.STRING:
            value = f'"{attribute.value}"'
            if attribute.value:
                value += f' (Raw: "{attribute.value}")'
        else:
            value = attribute.value
        text += f"{pad}  A: {name}={value}\n"
    return text + "".join(_print(child, indent + 4) for child in element.children)


@given(_elements(3))
def test_reads_back_what_the_printer_prints(root: XmlElement) -> None:
    output = f"N: android={ANDROID_NAMESPACE} (line=1)\n" + _print(root, 2)

    assert parse_xmltree(output) == root
