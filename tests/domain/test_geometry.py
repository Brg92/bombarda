# SPDX-License-Identifier: Apache-2.0
"""Coordinates and Bounds."""

import pytest
from hypothesis import assume, given
from hypothesis import strategies as st

from bombarda.domain.errors import InvariantViolation
from bombarda.domain.geometry import Bounds, Coordinates

PIXELS = st.integers(-5000, 5000)
SIZES = st.integers(0, 5000)


def test_coordinates_start_at_zero() -> None:
    assert Coordinates(0, 0) == Coordinates(0, 0)


@pytest.mark.parametrize(("x", "y"), [(-1, 0), (0, -1)])
def test_coordinates_cannot_be_negative(x: int, y: int) -> None:
    with pytest.raises(InvariantViolation):
        Coordinates(x, y)


def test_bounds_can_be_off_screen_and_have_a_zero_area() -> None:
    assert Bounds(-10, -10, -10, -10).left == -10


@pytest.mark.parametrize(("right", "bottom"), [(4, 5), (5, 4)])
def test_bounds_edges_are_ordered(right: int, bottom: int) -> None:
    with pytest.raises(InvariantViolation):
        Bounds(5, 5, right, bottom)


def test_center_is_rounded_down() -> None:
    assert Bounds(0, 0, 1, 3).center() == Coordinates(0, 1)


def test_center_of_partially_visible_bounds_can_be_on_screen() -> None:
    assert Bounds(-2, -2, 2, 2).center() == Coordinates(0, 0)


@pytest.mark.parametrize(
    "bounds",
    [Bounds(5, 0, 5, 10), Bounds(0, 5, 10, 5), Bounds(-1, 0, 0, 10), Bounds(0, -1, 10, 0)],
)
def test_center_needs_an_area_and_an_on_screen_center(bounds: Bounds) -> None:
    with pytest.raises(InvariantViolation):
        bounds.center()


@given(PIXELS, PIXELS, SIZES, SIZES)
def test_center_is_inside_the_bounds_or_rejected(
    left: int, top: int, width: int, height: int
) -> None:
    bounds = Bounds(left, top, left + width, top + height)
    x = (2 * left + width) // 2
    y = (2 * top + height) // 2
    assume(width > 0 and height > 0)

    if x < 0 or y < 0:
        with pytest.raises(InvariantViolation):
            bounds.center()
    else:
        center = bounds.center()
        assert bounds.left <= center.x < bounds.right
        assert bounds.top <= center.y < bounds.bottom
