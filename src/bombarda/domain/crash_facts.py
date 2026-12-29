# SPDX-License-Identifier: Apache-2.0
"""What the application knows about a crash and the sentinel does not, and its severity.

The facts come from the commands of the session (docs/07-state-machine.md §4.2) and the rules
that turn them into a severity are those of ADR-0020 (domain model §3.5).
"""

from dataclasses import dataclass
from enum import Enum

from bombarda.domain.crash import CrashKind, Severity


class TriggerClass(Enum):
    """What the app was doing when it failed, by the command the crash is blamed on."""

    USER_FLOW = "user_flow"  # the blamed command was anything but an Intent
    EXTERNAL_INTENT = "external_intent"  # the blamed command was an Intent
    UNKNOWN = "unknown"  # no command could be blamed


@dataclass(frozen=True)
class CrashFacts:
    """The context of one crash, added by the application."""

    trigger: TriggerClass
    during_startup: bool
    in_crash_loop: bool


def classify(kind: CrashKind, facts: CrashFacts) -> Severity:
    """The severity of a crash, by the first rule that matches (ADR-0020).

    A failure of the app is CRITICAL when it is native or when it happens at start or in a crash
    loop, MEDIUM when it is an ANR or follows an Intent, and HIGH otherwise. Logged exceptions and
    StrictMode violations are LOW.
    """
    if not kind.is_failure:
        return Severity.LOW
    if kind is CrashKind.NATIVE:
        return Severity.CRITICAL
    if kind is CrashKind.ANR:
        return Severity.MEDIUM
    if facts.in_crash_loop or facts.during_startup:
        return Severity.CRITICAL
    if facts.trigger is TriggerClass.EXTERNAL_INTENT:
        return Severity.MEDIUM
    return Severity.HIGH
