# SPDX-License-Identifier: Apache-2.0
"""ComponentName, IntentExtra and IntentSpec."""

from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName
from bombarda.domain.intent import (
    ComponentKind,
    ComponentName,
    ExtraType,
    ExtraValue,
    IntentExtra,
    IntentSpec,
)

PACKAGE = PackageName("com.example.app")

# One strategy per Python shape of a value, with the declared types that accept it. Lists are
# not empty here: an empty tuple fits both list types.
SHAPES: list[tuple[st.SearchStrategy[Any], frozenset[ExtraType]]] = [
    (st.text(), frozenset({ExtraType.STRING, ExtraType.URI, ExtraType.COMPONENT})),
    (st.booleans(), frozenset({ExtraType.BOOLEAN})),
    (st.integers(), frozenset({ExtraType.INT, ExtraType.LONG})),
    (st.floats(), frozenset({ExtraType.FLOAT})),
    (st.lists(st.integers(), min_size=1).map(tuple), frozenset({ExtraType.INT_LIST})),
    (st.lists(st.text(), min_size=1).map(tuple), frozenset({ExtraType.STRING_LIST})),
    (st.none(), frozenset({ExtraType.NULL})),
]


@given(st.sampled_from(SHAPES), st.sampled_from(ExtraType), st.data())
def test_an_extra_holds_only_values_of_its_declared_type(
    shape: tuple[st.SearchStrategy[Any], frozenset[ExtraType]],
    declared: ExtraType,
    data: st.DataObject,
) -> None:
    strategy, accepting = shape
    value: ExtraValue = data.draw(strategy)

    if declared in accepting:
        assert IntentExtra("k", declared, value).value is value
    else:
        with pytest.raises(InvariantViolation):
            IntentExtra("k", declared, value)


@pytest.mark.parametrize("declared", [ExtraType.INT_LIST, ExtraType.STRING_LIST])
def test_a_list_extra_can_be_empty(declared: ExtraType) -> None:
    assert IntentExtra("k", declared, ()).value == ()


@pytest.mark.parametrize(
    ("declared", "value"),
    [
        (ExtraType.INT_LIST, (1, True)),
        (ExtraType.INT_LIST, (1, "2")),
        (ExtraType.STRING_LIST, ("1", 2)),
        (ExtraType.INT_LIST, [1]),
        (ExtraType.STRING_LIST, ["a"]),
    ],
)
def test_a_list_extra_is_a_tuple_of_one_type(declared: ExtraType, value: Any) -> None:
    with pytest.raises(InvariantViolation):
        IntentExtra("k", declared, value)


def test_the_key_of_an_extra_is_not_empty() -> None:
    with pytest.raises(InvariantViolation):
        IntentExtra("", ExtraType.NULL, None)


def test_a_mismatch_does_not_quote_the_value() -> None:
    with pytest.raises(InvariantViolation) as raised:
        IntentExtra("k", ExtraType.INT, "hunter2")

    assert "hunter2" not in str(raised.value)


@pytest.mark.parametrize(
    "class_name", ["a.B", "com.example.app.MainActivity", "com.example.Outer$Inner"]
)
def test_component_name_takes_a_fully_qualified_class(class_name: str) -> None:
    component = ComponentName(PACKAGE, class_name, ComponentKind.ACTIVITY)

    assert component.class_name == class_name


@pytest.mark.parametrize("class_name", ["", "Main", ".Main", "com.example.", "com..Main"])
def test_component_name_rejects_other_class_names(class_name: str) -> None:
    with pytest.raises(InvariantViolation):
        ComponentName(PACKAGE, class_name, ComponentKind.ACTIVITY)


@pytest.mark.parametrize(
    "intent",
    [
        lambda: IntentSpec(action="android.intent.action.VIEW"),
        lambda: IntentSpec(component=ComponentName(PACKAGE, "a.B", ComponentKind.SERVICE)),
        lambda: IntentSpec(data_uri="::not a uri::"),
        lambda: IntentSpec(data_uri=""),
    ],
)
def test_one_of_action_component_or_data_uri_is_enough(intent: Any) -> None:
    assert intent().flags == 0


def test_an_intent_needs_an_action_a_component_or_a_data_uri() -> None:
    with pytest.raises(InvariantViolation):
        IntentSpec(extras=(IntentExtra("k", ExtraType.NULL, None),), categories=("c",))


def test_extra_keys_are_unique() -> None:
    first = IntentExtra("a", ExtraType.INT, 1)
    second = IntentExtra("b", ExtraType.INT, 1)

    assert IntentSpec(action="x", extras=(first, second)).extras == (first, second)
    with pytest.raises(InvariantViolation):
        IntentSpec(action="x", extras=(first, IntentExtra("a", ExtraType.STRING, "1")))


def test_flags_are_not_negative() -> None:
    assert IntentSpec(action="x", flags=0x10000000).flags == 0x10000000
    with pytest.raises(InvariantViolation):
        IntentSpec(action="x", flags=-1)
