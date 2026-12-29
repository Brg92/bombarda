# SPDX-License-Identifier: Apache-2.0
"""Crash occurrences grouped into findings by their signature (ADR-0048)."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise

from bombarda.domain.command_history import ExecutedCommand
from bombarda.domain.crash import CrashEvent, Severity
from bombarda.domain.crash_facts import CrashFacts, classify
from bombarda.domain.crash_signature import CrashSignature, SignaturePrecision
from bombarda.domain.errors import InvariantViolation
from bombarda.domain.identity import PackageName

# How far a stackless occurrence may be from an occurrence of the traced group it joins.
STACKLESS_MERGE_WINDOW = timedelta(seconds=30)


@dataclass(frozen=True)
class CrashOccurrence:
    """One crash, the signature computed for it and the context the application knows.

    `history` is the commands started at or before the crash, in order (`CommandRingBuffer.until`),
    and `history_truncated` says that older commands were dropped, so it may be partial. The
    time of `event` is host time: the application converts it before it builds the occurrence.
    `blamed` is the sequence of the command in `history` that the crash is attributed to, where
    its reproduction steps can end (ADR-0062); the facts are about that command.
    """

    event: CrashEvent
    signature: CrashSignature
    facts: CrashFacts
    history: tuple[ExecutedCommand, ...]
    history_truncated: bool
    blamed: int | None = None

    def __post_init__(self) -> None:
        if self.signature.kind is not self.event.kind:
            raise InvariantViolation(
                f"a {self.event.kind.value} crash cannot have a "
                f"{self.signature.kind.value} signature"
            )
        sequences = [entry.sequence for entry in self.history]
        if any(later <= earlier for earlier, later in pairwise(sequences)):
            raise InvariantViolation("the history of a crash is ordered by sequence")
        if any(entry.started_at > self.event.occurred_at for entry in self.history):
            raise InvariantViolation("the history of a crash holds no command started after it")
        if self.blamed is not None and self.blamed not in sequences:
            raise InvariantViolation("a crash is blamed on a command of its history")

    @property
    def severity(self) -> Severity:
        return classify(self.event.kind, self.facts)

    @property
    def is_stackless(self) -> bool:
        return self.signature.precision is SignaturePrecision.MINIMAL


def _order(occurrence: CrashOccurrence) -> tuple[datetime, str]:
    return (occurrence.event.occurred_at, occurrence.event.id)


@dataclass(frozen=True)
class CrashGroup:
    """One finding: every occurrence of one crash, none discarded (ADR-0020).

    Each occurrence has the group's digest, or is a stackless occurrence of the same kind
    and error type merged into a traced group. Occurrences are ordered by time, then id.
    """

    signature: CrashSignature
    occurrences: tuple[CrashOccurrence, ...]

    def __post_init__(self) -> None:
        if not self.occurrences:
            raise InvariantViolation("a crash group needs at least one occurrence")
        if len({o.event.package for o in self.occurrences}) > 1:
            raise InvariantViolation("a crash group holds the crashes of one package")
        digest = self.signature.digest
        if not any(o.signature.digest == digest for o in self.occurrences):
            raise InvariantViolation("a crash group needs an occurrence with its own signature")
        for occurrence in self.occurrences:
            if occurrence.signature.digest != digest and not self._accepts_merged(occurrence):
                raise InvariantViolation(
                    f"crash {occurrence.event.id} does not belong to this crash group"
                )
        orders = [_order(o) for o in self.occurrences]
        if orders != sorted(orders):
            raise InvariantViolation("crash group occurrences are ordered by time, then id")
        if len({o.event.id for o in self.occurrences}) != len(self.occurrences):
            raise InvariantViolation("a crash appears once in a crash group")

    def _accepts_merged(self, occurrence: CrashOccurrence) -> bool:
        return (
            self.signature.precision is not SignaturePrecision.MINIMAL
            and occurrence.is_stackless
            and occurrence.signature.kind is self.signature.kind
            and occurrence.signature.error_type == self.signature.error_type
        )

    @property
    def package(self) -> PackageName:
        return self.occurrences[0].event.package

    @property
    def severity(self) -> Severity:
        """The worst severity of its occurrences: a later occurrence can raise it (ADR-0020)."""
        return max(o.severity for o in self.occurrences)

    def add(self, occurrence: CrashOccurrence) -> "CrashGroup":
        """Return this group with one more occurrence, kept in order."""
        merged = sorted((*self.occurrences, occurrence), key=_order)
        return CrashGroup(self.signature, tuple(merged))


def _within(occurrence: CrashOccurrence, group: list[CrashOccurrence], window: timedelta) -> bool:
    instant = occurrence.event.occurred_at
    return any(abs(o.event.occurred_at - instant) <= window for o in group)


def group_crashes(
    occurrences: Iterable[CrashOccurrence], window: timedelta = STACKLESS_MERGE_WINDOW
) -> tuple[CrashGroup, ...]:
    """Group occurrences by package and digest, keeping every one of them.

    A stackless occurrence joins the traced group of the same package, kind and error type
    that has an occurrence at most `window` away; when more than one matches it stays in
    its own group. The result does not depend on the order of `occurrences`.
    """
    if window < timedelta():
        raise InvariantViolation(f"a merge window cannot be negative, got {window}")
    ordered = sorted(occurrences, key=_order)
    if len({o.event.id for o in ordered}) != len(ordered):
        raise InvariantViolation("a crash can be grouped only once")

    by_key: dict[tuple[PackageName, str], list[CrashOccurrence]] = {}
    signatures: dict[tuple[PackageName, str], CrashSignature] = {}
    for occurrence in ordered:
        key = (occurrence.event.package, occurrence.signature.digest)
        by_key.setdefault(key, []).append(occurrence)
        signatures.setdefault(key, occurrence.signature)

    traced = {key: list(group) for key, group in by_key.items() if not group[0].is_stackless}
    stackless = [o for o in ordered if o.is_stackless]
    for occurrence in stackless:
        signature = occurrence.signature
        matches = [
            key
            for key, group in traced.items()
            if key[0] == occurrence.event.package
            and signatures[key].kind is signature.kind
            and signatures[key].error_type == signature.error_type
            and _within(occurrence, group, window)
        ]
        if len(matches) == 1:
            by_key[matches[0]].append(occurrence)
            by_key[(occurrence.event.package, signature.digest)].remove(occurrence)

    groups = [
        CrashGroup(signatures[key], tuple(sorted(group, key=_order)))
        for key, group in by_key.items()
        if group
    ]
    return tuple(sorted(groups, key=lambda g: (_order(g.occurrences[0]), g.signature.digest)))


def add_occurrence(
    groups: Iterable[CrashGroup],
    occurrence: CrashOccurrence,
    window: timedelta = STACKLESS_MERGE_WINDOW,
) -> tuple[CrashGroup, ...]:
    """Rebuild the groups with one more occurrence.

    A later traced occurrence can make an earlier merge ambiguous, so the groups are rebuilt
    from every occurrence; they are final only at the end of the session.
    """
    held = [o for group in groups for o in group.occurrences]
    return group_crashes((*held, occurrence), window)
