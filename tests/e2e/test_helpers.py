# SPDX-License-Identifier: Apache-2.0
"""The helpers of the end-to-end tests, without a device: they run in CI (ADR-0061)."""

from dataclasses import replace

import pytest

from bombarda.domain.crash import CrashKind, Severity
from bombarda.domain.crash_signature import signature_of
from tests.e2e.oracle import BLIND_ENTRIES, BUTTON_ENTRIES, PACKAGE, Entry, disagreements
from tests.e2e.order import distinct_in_order, first_difference
from tests.e2e.screen import centre_of
from tests.e2e.summary import Finding, parse_summary
from tests.fakes.dummy_app import DUMMY_APP
from tests.infrastructure.platforms.android.test_sentinel_golden import play
from tests.test_cli_summary import group, summary

_BY_ID = {entry.id: entry for entry in BLIND_ENTRIES}


def _finding(entry: Entry) -> Finding:
    severity = Severity.MEDIUM if entry.kind.is_failure else Severity.LOW
    return Finding(severity, entry.kind, entry.error_type, 1, None, entry.top_frame)


def test_reads_the_groups_and_the_seed_of_the_rendered_summary() -> None:
    lines = summary(
        groups=(
            group(CrashKind.ANR, "Input dispatching timed out"),
            group(CrashKind.JAVA, "java.lang.NullPointerException", "a.B.c", count=3),
            group(CrashKind.JAVA, "java.lang.Error", "a.D.e", package="other.app"),
        )
    )

    parsed = parse_summary("Using:      emulator-5554\n" + "\n".join(lines) + "\n")

    assert parsed.seed == 1234567890
    by_error = {finding.error_type: finding for finding in parsed.findings}
    assert len(by_error) == len(parsed.findings) == 3
    npe = by_error["java.lang.NullPointerException"]
    assert (npe.kind, npe.occurrences, npe.package, npe.top_frame) == (
        CrashKind.JAVA,
        3,
        None,
        "a.B.c",
    )
    assert by_error["java.lang.Error"].package == "other.app"
    assert by_error["Input dispatching timed out"].kind is CrashKind.ANR


def test_an_output_that_does_not_end_with_the_seed_is_refused() -> None:
    with pytest.raises(ValueError, match="seed"):
        parse_summary("Session ended: stopped by an error\n")


def test_the_catalog_found_once_each_is_no_disagreement() -> None:
    assert disagreements([_finding(entry) for entry in BLIND_ENTRIES]) == []


def test_reports_what_is_missing_twice_wrong_or_unexpected() -> None:
    findings = [_finding(entry) for entry in BLIND_ENTRIES if entry.id not in ("INT-02", "LOW-01")]
    findings.append(_finding(_BY_ID["DL-01"]))
    findings.append(replace(_finding(_BY_ID["LOW-01"]), severity=Severity.HIGH))
    control = replace(_finding(_BY_ID["INT-01"]), top_frame=f"{PACKAGE}.SafeProfileActivity.x")

    assert disagreements([*findings, control]) == [
        "INT-02: missing",
        "DL-01: in 2 groups",
        "LOW-01: HIGH, not LOW",
        f"unexpected: java java.lang.NullPointerException at {PACKAGE}.SafeProfileActivity.x",
    ]


@pytest.mark.asyncio
@pytest.mark.parametrize("android", ["android16", "android10"])
async def test_the_oracle_agrees_with_the_golden_samples(android: str) -> None:
    events = await play(
        f"{android}/dummy-java-stream.log", f"{android}/dummy-java-events.log", PACKAGE
    )

    signed = [
        (s.kind, s.error_type, s.frames[0])
        for s in (signature_of(e, DUMMY_APP.namespaces) for e in events)
    ]

    expected = [_BY_ID[name] for name in ("LOW-01", "LOW-02", "INT-01")]
    assert signed == [(e.kind, e.error_type, e.top_frame) for e in expected]


@pytest.mark.asyncio
@pytest.mark.parametrize("android", ["android16", "android10"])
@pytest.mark.parametrize(
    ("button", "sample"), [("anr_01", "anr"), ("nat_01", "native"), ("flood_01", "flood")]
)
async def test_the_button_entries_agree_with_the_golden_samples(
    android: str, button: str, sample: str
) -> None:
    events = await play(
        f"{android}/dummy-{sample}-stream.log", f"{android}/dummy-{sample}-events.log", PACKAGE
    )

    [failure] = [event for event in events if event.kind.is_failure]
    assert (failure.kind, failure.error_type) == BUTTON_ENTRIES[button]


def test_an_order_is_compared_over_distinct_items_and_the_common_length() -> None:
    assert distinct_in_order("abacb") == ["a", "b", "c"]
    assert first_difference("abc", "abcd") is None
    assert first_difference("abc", "axc") == 1


def test_the_centre_of_a_button_is_read_from_the_dump() -> None:
    dump = (
        '<hierarchy><node bounds="[0,0][9,9]"><node resource-id="dev.bombarda.dummy:id/nat_01" '
        'bounds="[10,20][30,60]" /></node></hierarchy>'
    )

    assert centre_of(dump, "nat_01") == (20, 40)
    with pytest.raises(ValueError, match="anr_01"):
        centre_of(dump, "anr_01")
