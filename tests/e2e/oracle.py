# SPDX-License-Identifier: Apache-2.0
"""What a device run on the dummy app must find, from its crash catalog (ADR-0061)."""

from collections.abc import Sequence
from dataclasses import dataclass

from bombarda.domain.crash import CrashKind, Severity
from tests.e2e.summary import Finding

PACKAGE = "dev.bombarda.dummy"


@dataclass(frozen=True)
class Entry:
    """A catalog entry as its group shows it: kind, error type and top application frame."""

    id: str
    kind: CrashKind
    error_type: str
    top_frame: str

    @property
    def severity(self) -> Severity:
        """What the catalog says of every blind entry: a crash after an Intent, or a log line."""
        return Severity.MEDIUM if self.kind.is_failure else Severity.LOW

    def matches(self, finding: Finding) -> bool:
        return (finding.kind, finding.error_type, finding.top_frame) == (
            self.kind,
            self.error_type,
            self.top_frame,
        )


def _java(identifier: str, error_type: str, method: str) -> Entry:
    return Entry(identifier, CrashKind.JAVA, error_type, f"{PACKAGE}.{method}")


# The entries `run --blind` reaches: an intent or a process start triggers each of them.
BLIND_ENTRIES = (
    _java("INT-01", "java.lang.NullPointerException", "ProfileActivity.onCreate"),
    _java("INT-02", "java.lang.ClassCastException", "LabelActivity.onCreate"),
    _java("INT-04", "java.lang.NullPointerException", "SyncService.onStartCommand"),
    _java("INT-05", f"{PACKAGE}.MalformedDummyUriException", "ImportActivity.onCreate"),
    _java("DL-01", "java.lang.NumberFormatException", "ItemActivity.onCreate"),
    _java("DL-02", "java.lang.IndexOutOfBoundsException", "ItemActivity.onCreate"),
    Entry(
        "LOW-01",
        CrashKind.NON_FATAL,
        "java.lang.IllegalStateException",
        f"{PACKAGE}.DummyApplication.loadSettings",
    ),
    Entry(
        "LOW-02",
        CrashKind.STRICT_MODE,
        "android.os.strictmode.DiskReadViolation",
        f"{PACKAGE}.DummyApplication.readDiskOnMainThread",
    ),
)

# The entries behind a button, by the resource id of the button: kind and error type.
BUTTON_ENTRIES = {
    "anr_01": (CrashKind.ANR, "Input dispatching timed out"),
    "nat_01": (CrashKind.NATIVE, "SIGSEGV"),
    "flood_01": (CrashKind.JAVA, "java.lang.IllegalStateException"),
}


def disagreements(findings: Sequence[Finding]) -> list[str]:
    """How the findings of a blind run differ from the catalog, one line each; none when right.

    Severity follows the command a crash is blamed on, so it checks that too (ADR-0062).
    """
    lines: list[str] = []
    for entry in BLIND_ENTRIES:
        found = [finding for finding in findings if entry.matches(finding)]
        if not found:
            lines.append(f"{entry.id}: missing")
        elif len(found) > 1:
            lines.append(f"{entry.id}: in {len(found)} groups")
        lines.extend(
            f"{entry.id}: {finding.severity.name}, not {entry.severity.name}"
            for finding in found
            if finding.severity is not entry.severity
        )
    for finding in findings:
        known = any(entry.matches(finding) for entry in BLIND_ENTRIES)
        if not known or finding.package is not None:
            lines.append(
                f"unexpected: {finding.kind.value} {finding.error_type} at {finding.top_frame}"
            )
    return lines
