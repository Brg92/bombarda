# SPDX-License-Identifier: Apache-2.0
"""The default values of the resources of an APK, from `aapt2 dump resources` (ADR-0047).

Each resource is printed as `resource 0x7f020000 type/name`, followed by one line for each
configuration: `(qualifiers) value`. Only the default configuration `()` is kept, and only a value
that fits on its line: a string in quotes, or a bare token such as `true`.
"""

import re

_RESOURCE = re.compile(r"^\s*resource (0x[0-9a-fA-F]{8}) \S+")
_DEFAULT = re.compile(r'^\s*\(\) (?:"(?P<string>[^"\n]*)"|(?P<token>[^\s"(]\S*))$')


def default_values(output: str) -> dict[int, str]:
    """The value of each resource in the default configuration, by resource id."""
    values: dict[int, str] = {}
    current: int | None = None
    for line in output.splitlines():
        if resource := _RESOURCE.match(line):
            current = int(resource[1], 16)
        elif current is not None and (value := _DEFAULT.match(line)):
            values.setdefault(
                current, value["string"] if value["string"] is not None else value["token"]
            )
    return values
