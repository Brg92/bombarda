# SPDX-License-Identifier: Apache-2.0
"""Reads from the printed summary of a run what ADR-0057 fixes: the groups and the seed."""

import itertools
import re
from dataclasses import dataclass

from bombarda.domain.crash import CrashKind, Severity

_GROUP = re.compile(
    r"^  \d+\. (?P<severity>[A-Z]+) +(?P<kind>[a-z_]+)  (?P<error>.+?)  "
    r"\u00d7(?P<count>\d+)(?:  \[(?P<package>.+)\])?$"
)
_SEED = re.compile(r"^Seed: +(\d+)$")


@dataclass(frozen=True)
class Finding:
    """One group: `package` is `None` for the target of the run."""

    severity: Severity
    kind: CrashKind
    error_type: str
    occurrences: int
    package: str | None
    top_frame: str


@dataclass(frozen=True)
class Summary:
    findings: tuple[Finding, ...]
    seed: int


def parse_summary(text: str) -> Summary:
    """Parse the output of `run`; raise `ValueError` when it does not end with the seed."""
    lines = text.rstrip("\n").split("\n")
    seed = _SEED.match(lines[-1])
    if seed is None:
        raise ValueError(f"the output does not end with the seed: {lines[-1]!r}")
    findings: list[Finding] = []
    for line, below in itertools.pairwise(lines):
        group = _GROUP.match(line)
        if group is not None:
            findings.append(
                Finding(
                    Severity[group["severity"]],
                    CrashKind(group["kind"]),
                    group["error"],
                    int(group["count"]),
                    group["package"],
                    below.strip(),
                )
            )
    return Summary(tuple(findings), int(seed[1]))
