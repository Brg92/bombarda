# SPDX-License-Identifier: Apache-2.0
"""The UI tree of a screen, and how a command remembers one of its nodes."""

from collections.abc import Iterator
from dataclasses import dataclass
from enum import Enum

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.geometry import Bounds


class NodeRole(Enum):
    BUTTON = "button"
    TEXT_INPUT = "text_input"
    TEXT = "text"
    IMAGE = "image"
    TOGGLE = "toggle"
    LIST = "list"
    WEB_CONTENT = "web_content"
    CONTAINER = "container"
    OTHER = "other"


class NodeTrait(Enum):
    CLICKABLE = "clickable"
    LONG_CLICKABLE = "long_clickable"
    SCROLLABLE = "scrollable"
    FOCUSABLE = "focusable"
    ENABLED = "enabled"
    CHECKED = "checked"
    PASSWORD = "password"


@dataclass(frozen=True, eq=False, repr=False)
class UINode:
    """A node of the UI tree, with its descendants.

    `hint` is the placeholder text of an input. A password node holds no text: the adapter
    drops it, and the node rejects it as a second line of defence (ADR-0025).

    A tree can be arbitrarily deep, so equality and hashing do not recurse, and `repr` shows
    the number of children instead of the children. The versions a dataclass generates would
    exceed the recursion limit.
    """

    role: NodeRole
    bounds: Bounds
    traits: frozenset[NodeTrait]
    class_name: str | None = None
    resource_id: str | None = None
    text: str | None = None
    description: str | None = None
    hint: str | None = None
    children: tuple["UINode", ...] = ()

    def __post_init__(self) -> None:
        if NodeTrait.PASSWORD in self.traits and self.text is not None:
            # The text stays out of the message.
            raise InvariantViolation("a password node cannot hold text")

    @property
    def label(self) -> str | None:
        """The first of `text`, `description` and `hint` that is not empty.

        Which one a control fills depends on the UI stack.
        """
        return self.text or self.description or self.hint or None

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, UINode):
            return NotImplemented
        pairs = zip(self._preorder(), other._preorder(), strict=True)
        return all(mine == theirs for mine, theirs in pairs)

    def __hash__(self) -> int:
        return hash(tuple(self._preorder()))

    def __repr__(self) -> str:
        return (
            f"UINode(role={self.role}, bounds={self.bounds!r}, traits={self.traits!r}, "
            f"class_name={self.class_name!r}, resource_id={self.resource_id!r}, "
            f"text={self.text!r}, description={self.description!r}, hint={self.hint!r}, "
            f"children=<{len(self.children)}>)"
        )

    def _preorder(self) -> Iterator[tuple[object, ...]]:
        """Yield the own values of every node of the tree, parents before children.

        Each entry ends with the number of children, so two trees give the same sequence only
        if they have the same shape.
        """
        pending: list[UINode] = [self]
        while pending:
            node = pending.pop()
            yield (
                node.role,
                node.bounds,
                node.traits,
                node.class_name,
                node.resource_id,
                node.text,
                node.description,
                node.hint,
                len(node.children),
            )
            pending.extend(reversed(node.children))


@dataclass(frozen=True)
class NodeSelector:
    """How a command remembers its target, for replay and reports.

    At least one of `resource_id`, `description` and `text` is not empty. `index` tells apart
    the nodes that match.
    """

    resource_id: str | None = None
    description: str | None = None
    text: str | None = None
    index: int = 0

    def __post_init__(self) -> None:
        if self.index < 0:
            raise InvariantViolation(f"an index cannot be negative, got {self.index}")
        if not (self.resource_id or self.description or self.text):
            raise InvariantViolation("a selector needs a resource id, a description or a text")
