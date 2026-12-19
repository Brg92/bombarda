# SPDX-License-Identifier: Apache-2.0
"""The output of `aapt2 dump xmltree`, read into a tree of elements (ADR-0047).

`aapt2` prints an element as `E: name (line=N)`, its attributes as `A:` lines two spaces deeper
and its children four spaces deeper; a namespace declaration `N:` before an element adds two
spaces. A string is printed as `"value" (Raw: "value")` and may hold line breaks.
"""

import re
from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum

ANDROID_NAMESPACE = "http://schemas.android.com/apk/res/android"


class ValueKind(Enum):
    STRING = "string"  # quoted in the output
    REFERENCE = "reference"  # `@0x7f010000`, a resource
    ATTRIBUTE = "attribute"  # `?0x7f010000`, a theme attribute
    LITERAL = "literal"  # a number, a boolean or another bare token


@dataclass(frozen=True)
class XmlAttribute:
    namespace: str | None  # the URI, or None
    name: str
    resource_id: int | None
    value: str  # the string without quotes, or the token as printed
    kind: ValueKind


@dataclass(frozen=True)
class XmlElement:
    name: str
    line: int
    attributes: tuple[XmlAttribute, ...] = ()
    children: tuple["XmlElement", ...] = ()

    def elements(self, name: str) -> Iterator["XmlElement"]:
        """The children with this name, in order."""
        return (child for child in self.children if child.name == name)

    def attribute(self, name: str, resource_id: int | None = None) -> XmlAttribute | None:
        """An attribute: by resource id when it has one, else by name.

        With a `resource_id`, an attribute of the `android:` namespace is looked for, as the
        platform reads it; without, one with no namespace.
        """
        for attribute in self.attributes:
            if attribute.resource_id is not None and resource_id is not None:
                if attribute.resource_id == resource_id:
                    return attribute
            elif attribute.name == name and attribute.namespace == (
                ANDROID_NAMESPACE if resource_id is not None else None
            ):
                return attribute
        return None


class MalformedXmlTree(ValueError):
    """The output is not one `aapt2 dump xmltree` prints."""


_LINE = re.compile(r"(?P<indent> *)(?P<tag>[NEAT]): ")
_NAMESPACE = re.compile(r"[^=\n]*=[^\n]*\(line=\d+\)\n")
_ELEMENT = re.compile(r"(?P<name>[^\s()]+) \(line=(?P<line>\d+)\)\n")
_TEXT = re.compile(r"'(?s:.*?)'\n(?= *[NEAT]: |\Z)")
# `[namespace:]name[(resource id)]=`: a namespace is a URI and holds colons, a name does not.
_NAME = re.compile(
    r"(?:(?P<namespace>[^=\n]*):)?(?P<name>[^:=(\n]+)(?:\((?P<id>0x[0-9a-fA-F]{1,8})\))?="
)
# A string is printed twice, as it is, and may hold line breaks: both copies are consumed. Some
# tools keep the raw text of a literal too, as in `=1 (Raw: "1")`: that copy is left out.
_VALUE = re.compile(
    r'(?:"(?P<string>(?s:.*?))" \(Raw: "(?P=string)"\)|"(?P<plain>[^"\n]*)"'
    r'|(?P<other>[^"\n]*?)(?: \(Raw: "[^"\n]*"\))?)\n'
)


@dataclass
class _Building:
    """An element whose children are still being read."""

    name: str
    line: int
    indent: int
    attributes: list[XmlAttribute]
    children: list[XmlElement]

    def done(self) -> XmlElement:
        return XmlElement(self.name, self.line, tuple(self.attributes), tuple(self.children))


def parse_xmltree(output: str) -> XmlElement:
    """The root element of the output, or `MalformedXmlTree`."""
    text = output.replace("\r\n", "\n")
    if text and not text.endswith("\n"):
        text += "\n"
    roots: list[XmlElement] = []
    stack: list[_Building] = []
    position = 0
    while position < len(text):
        line = _LINE.match(text, position)
        if line is None:
            raise MalformedXmlTree(f"unexpected text at offset {position}")
        indent = len(line["indent"])
        position = line.end()
        match line["tag"]:
            case "N":
                position = _consume(_NAMESPACE, text, position, "namespace").end()
            case "E":
                element = _consume(_ELEMENT, text, position, "element")
                position = element.end()
                while stack and stack[-1].indent >= indent - 2:
                    _close(stack, roots)
                stack.append(_Building(element["name"], int(element["line"]), indent, [], []))
            case "A":
                if not stack or indent != stack[-1].indent + 2 or stack[-1].children:
                    raise MalformedXmlTree(f"an attribute outside an element at offset {position}")
                attribute, position = _attribute(text, position)
                stack[-1].attributes.append(attribute)
            case _:  # "T": text between elements, which a manifest does not use
                position = _consume(_TEXT, text, position, "text").end()
    while stack:
        _close(stack, roots)
    if len(roots) != 1:
        raise MalformedXmlTree(f"expected one root element, found {len(roots)}")
    return roots[0]


def _close(stack: list[_Building], roots: list[XmlElement]) -> None:
    element = stack.pop().done()
    (stack[-1].children if stack else roots).append(element)


def _consume(pattern: re.Pattern[str], text: str, position: int, what: str) -> re.Match[str]:
    match = pattern.match(text, position)
    if match is None:
        raise MalformedXmlTree(f"a malformed {what} line at offset {position}")
    return match


def _attribute(text: str, position: int) -> tuple[XmlAttribute, int]:
    name = _consume(_NAME, text, position, "attribute")
    value = _consume(_VALUE, text, name.end(), "attribute")
    resource_id = int(name["id"], 16) if name["id"] is not None else None
    if (string := value["string"]) is not None or (string := value["plain"]) is not None:
        content, kind = string, ValueKind.STRING
    else:
        content = value["other"]
        kind = (
            ValueKind.REFERENCE
            if content.startswith("@")
            else ValueKind.ATTRIBUTE
            if content.startswith("?")
            else ValueKind.LITERAL
        )
    attribute = XmlAttribute(name["namespace"] or None, name["name"], resource_id, content, kind)
    return attribute, value.end()
