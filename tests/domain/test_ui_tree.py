# SPDX-License-Identifier: Apache-2.0
"""NodeRole, NodeTrait, UINode and NodeSelector."""

from collections.abc import Callable

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.geometry import Bounds
from bombarda.domain.ui_tree import NodeRole, NodeSelector, NodeTrait, UINode

# None, empty and filled values all occur often.
FIELDS = st.none() | st.text(alphabet="ab", max_size=2)


def make_node(
    *,
    role: NodeRole = NodeRole.CONTAINER,
    traits: frozenset[NodeTrait] = frozenset(),
    resource_id: str | None = None,
    text: str | None = None,
    description: str | None = None,
    hint: str | None = None,
    children: tuple[UINode, ...] = (),
) -> UINode:
    return UINode(
        role=role,
        bounds=Bounds(0, 0, 10, 10),
        traits=traits,
        resource_id=resource_id,
        text=text,
        description=description,
        hint=hint,
        children=children,
    )


def chain(depth: int, *, leaf_text: str = "leaf") -> UINode:
    node = make_node(text=leaf_text)
    for _ in range(depth):
        node = make_node(children=(node,))
    return node


@given(FIELDS, FIELDS, FIELDS)
def test_the_label_is_the_first_filled_of_text_description_and_hint(
    text: str | None, description: str | None, hint: str | None
) -> None:
    node = make_node(text=text, description=description, hint=hint)
    filled = [value for value in (text, description, hint) if value]

    assert node.label == (filled[0] if filled else None)


@pytest.mark.parametrize("text", ["", "hunter2"])
def test_a_password_node_has_no_text(text: str) -> None:
    password = frozenset({NodeTrait.PASSWORD})

    assert make_node(traits=password, text=None, hint="Password").label == "Password"
    with pytest.raises(InvariantViolation) as raised:
        make_node(traits=password, text=text)

    assert "hunter2" not in str(raised.value)


def test_trees_with_the_same_content_are_equal_and_hash_alike() -> None:
    def build() -> UINode:
        return make_node(children=(make_node(text="a"), make_node(text="b")))

    assert build() == build()
    assert hash(build()) == hash(build())
    assert len({build(), build()}) == 1


@pytest.mark.parametrize(
    "other",
    [
        make_node(),
        make_node(children=(make_node(text="b"), make_node(text="a"))),
        make_node(children=(make_node(text="a", children=(make_node(text="b"),)),)),
        make_node(children=(make_node(text="a"), make_node(text="c"))),
    ],
    ids=["no children", "other order", "other shape", "other descendant"],
)
def test_trees_that_differ_are_not_equal(other: UINode) -> None:
    tree = make_node(children=(make_node(text="a"), make_node(text="b")))

    assert tree != other
    assert hash(tree) != hash(other)


def test_a_node_is_not_equal_to_other_types() -> None:
    assert make_node() != "node"


def test_repr_counts_the_children_instead_of_showing_them() -> None:
    tree = make_node(children=(make_node(text="inner"),))

    assert "children=<1>" in repr(tree)
    assert "inner" not in repr(tree)


def test_a_very_deep_tree_can_be_compared_hashed_and_shown() -> None:
    depth = 100_000
    tree = chain(depth)

    assert tree == chain(depth)
    assert hash(tree) == hash(chain(depth))
    assert tree != chain(depth, leaf_text="other")
    assert "children=<1>" in repr(tree)


@given(FIELDS, FIELDS, FIELDS, st.integers(-3, 3))
def test_a_selector_needs_a_field_and_a_non_negative_index(
    resource_id: str | None, description: str | None, text: str | None, index: int
) -> None:
    def build() -> NodeSelector:
        return NodeSelector(resource_id, description, text, index)

    if index >= 0 and (resource_id or description or text):
        assert build().index == index
    else:
        with pytest.raises(InvariantViolation):
            build()


@pytest.mark.parametrize(
    "selector",
    [
        lambda: NodeSelector(resource_id="id"),
        lambda: NodeSelector(description="description"),
        lambda: NodeSelector(text="text"),
    ],
    ids=["resource_id", "description", "text"],
)
def test_one_field_is_enough_for_a_selector(selector: Callable[[], NodeSelector]) -> None:
    assert selector().index == 0


def test_a_selector_index_starts_at_zero() -> None:
    assert NodeSelector(text="a", index=0).index == 0
    with pytest.raises(InvariantViolation):
        NodeSelector(text="a", index=-1)
