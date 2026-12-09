# SPDX-License-Identifier: Apache-2.0
"""Value objects for positions on the device screen, in pixels."""

from dataclasses import dataclass

from bombarda.domain.errors import InvariantViolation


@dataclass(frozen=True)
class Coordinates:
    """A point on the screen."""

    x: int
    y: int

    def __post_init__(self) -> None:
        if self.x < 0 or self.y < 0:
            raise InvariantViolation(f"coordinates cannot be negative, got ({self.x}, {self.y})")


@dataclass(frozen=True)
class Bounds:
    """A rectangle on the screen.

    Negative values are valid, for nodes that are off screen, and so is a zero area.
    """

    left: int
    top: int
    right: int
    bottom: int

    def __post_init__(self) -> None:
        if self.right < self.left or self.bottom < self.top:
            raise InvariantViolation(
                f"bounds need right >= left and bottom >= top, got "
                f"({self.left}, {self.top}, {self.right}, {self.bottom})"
            )

    def center(self) -> Coordinates:
        """Return the center, rounded down.

        Raise InvariantViolation if the area is zero, or, through Coordinates, if a coordinate of
        the center is negative. The size of the screen is not known here.
        """
        if self.left == self.right or self.top == self.bottom:
            raise InvariantViolation("bounds with a zero area have no center")
        return Coordinates((self.left + self.right) // 2, (self.top + self.bottom) // 2)
