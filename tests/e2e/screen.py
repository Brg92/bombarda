# SPDX-License-Identifier: Apache-2.0
"""Finds a view in a `uiautomator dump` of the dummy app."""

import re
from xml.etree import ElementTree

from tests.e2e.oracle import PACKAGE

_BOUNDS = re.compile(r"^\[(\d+),(\d+)\]\[(\d+),(\d+)\]$")


def centre_of(dump: str, resource_id: str) -> tuple[int, int]:
    """The centre of the view of the dummy app with this id; raise `ValueError` without one."""
    wanted = f"{PACKAGE}:id/{resource_id}"
    for node in ElementTree.fromstring(dump).iter("node"):
        if node.get("resource-id") == wanted:
            bounds = _BOUNDS.match(node.get("bounds", ""))
            if bounds is None:
                break
            left, top, right, bottom = (int(value) for value in bounds.groups())
            return (left + right) // 2, (top + bottom) // 2
    raise ValueError(f"the screen holds no view {wanted}")
