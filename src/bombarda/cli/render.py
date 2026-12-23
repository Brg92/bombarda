# SPDX-License-Identifier: Apache-2.0
"""What the commands print: the session, the listing of `list` and the report of `doctor`."""

import shlex
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta

import typer

from bombarda.application.doctor import DoctorReport
from bombarda.application.list_targets import DeviceListing
from bombarda.application.session.outcome import SessionOutcome
from bombarda.application.session.vectors import VectorCoverage
from bombarda.cli.flags import RunFlags, RunOptions
from bombarda.domain.crash import CrashKind, CrashSource, Severity
from bombarda.domain.crash_group import CrashGroup, CrashOccurrence
from bombarda.domain.device import DeviceInfo
from bombarda.domain.diagnostics import AdbDeviceState, CheckStatus
from bombarda.domain.events import CrashStreamGap, EndReason, SessionEnded
from bombarda.domain.identity import DeviceId, PackageName
from bombarda.domain.installed_app import InstalledApp
from bombarda.domain.seed import Seed
from bombarda.domain.session_config import NavigationMode
from bombarda.domain.session_context import SessionContext
from bombarda.domain.text import one_line


def render_listing(listing: DeviceListing) -> str:
    """Describe a device and its apps, one on each line with the package name first.

    Nothing is wrapped or cut, and text from the device is escaped so that it stays on its line
    (ADR-0038).
    """
    lines = [device_heading(listing.device)]
    if listing.error is None:
        lines += _app_lines(listing.apps)
    return "\n".join(lines)


def device_heading(device: DeviceInfo) -> str:
    traits = (f"API {device.os_api_level}", device.kind.value, device.link.value)
    return one_line(f"{device.id.value}: {', '.join((device.model, *traits))}")


def render_not_ready(device: AdbDeviceState) -> str:
    """A device that cannot be used yet, its state and what to do, on one line."""
    return one_line(f"{device.serial}: not ready ({device.state_name}): {device.hint}")


def _app_lines(apps: Sequence[InstalledApp]) -> list[str]:
    if not apps:
        return ["  No third-party apps"]
    return [f"  {row}" for row in app_rows(apps)]


def app_rows(apps: Sequence[InstalledApp]) -> list[str]:
    """The package and the version of each app, in two columns."""
    width = max(len(app.package.value) for app in apps)
    return [f"{app.package.value:<{width}}  {_version(app)}" for app in apps]


def _version(app: InstalledApp) -> str:
    name = "-" if app.version_name is None else one_line(app.version_name)
    return name if app.version_code is None else f"{name} ({app.version_code})"


def repeat_command(
    flags: RunFlags, *, seed: Seed, device: DeviceId | None, package: PackageName | None
) -> str:
    """The command line that runs the same session without a question (ADR-0043 f).

    It holds what was typed, what was chosen and the seed, and never `--api-base`, which may
    hold credentials.
    """
    arguments = ["bombarda"]
    values = (
        ("-d", None if device is None else device.value),
        ("-p", None if package is None else package.value),
        ("-a", flags.apk),
        ("--duration", flags.duration),
        ("--seed", seed.value),
        ("--model", flags.model),
        ("--config", flags.config),
        ("--mapping", flags.mapping),
        ("--source", flags.source),
        ("--out", flags.out),
    )
    for name, value in values:
        if value is not None:
            arguments += [name, str(value)]
    switches = (
        ("--maxima", flags.maxima),
        ("--blind", flags.blind),
        ("--save", flags.save),
        ("--polite", flags.polite),
        ("--wipe", flags.wipe),
        ("--no-pin", flags.no_pin),
        ("--no-redact", flags.no_redact),
    )
    arguments += [name for name, typed in switches if typed]
    # A path that is not valid UTF-8 cannot be printed as it is, as in the summary.
    return one_line(shlex.join(arguments)).encode(errors="backslashreplace").decode()


def summarize(options: RunOptions) -> str:
    """Describe the session that the options resolve to, one setting on each line.

    Every value is escaped, so that a path, a package or a model name cannot add a line or
    move the cursor.
    """
    if options.apk is not None:
        target = f"APK file {one_line(str(options.apk))}"
    elif options.package is not None:
        target = f"installed app {one_line(options.package.value)}"
    else:
        target = "chosen interactively"
    session = options.session
    navigation = (
        "blind, no LLM calls"
        if session.navigation is NavigationMode.BLIND
        else f"LLM, model {one_line(str(session.model))}"
    )
    minutes = session.active_duration // timedelta(minutes=1)
    device = one_line(options.device.value) if options.device else "detected automatically"
    return "\n".join(
        (
            f"Target:     {target}",
            f"Device:     {device}",
            f"Intensity:  {session.intensity.value}",
            f"Navigation: {navigation}",
            f"Duration:   {minutes} min of active time",
            f"Seed:       {session.seed.value}",
        )
    )


_STATUS_COLORS = {
    CheckStatus.OK: typer.colors.GREEN,
    CheckStatus.WARNING: typer.colors.YELLOW,
    CheckStatus.ERROR: typer.colors.RED,
}
_STATUS_WIDTH = 7
_NAME_WIDTH = 10
_ADVICE_INDENT = " " * (_STATUS_WIDTH + _NAME_WIDTH + 4)


def render_report(report: DoctorReport, *, color: bool) -> str:
    """One line for each check, the fix under it when there is one, and the count."""
    lines: list[str] = []
    for result in report.results:
        status = f"{result.status.value:<{_STATUS_WIDTH}}"
        if color:
            status = typer.style(status, fg=_STATUS_COLORS[result.status])
        # What programs and devices say can hold anything: it is escaped to stay on its line.
        lines.append(f"{status}  {result.name:<{_NAME_WIDTH}}  {one_line(result.detail)}")
        if result.advice:
            lines.append(f"{_ADVICE_INDENT}{one_line(result.advice)}")
    errors, warnings = report.count(CheckStatus.ERROR), report.count(CheckStatus.WARNING)
    lines.append(f"{plural(errors, 'error')}, {plural(warnings, 'warning')}")
    return "\n".join(lines)


def plural(count: int, noun: str) -> str:
    return f"{count} {noun}" if count == 1 else f"{count} {noun}s"


def use_color(*, terminal: bool, environ: Mapping[str, str]) -> bool:
    """Colour is for a terminal, and `NO_COLOR` turns it off (https://no-color.org)."""
    return terminal and not environ.get("NO_COLOR")


# The summary at the end of a run (ADR-0057).

_END_REASONS = {
    EndReason.TIMEOUT: "active time used up",
    EndReason.EXHAUSTED: "nothing left to try",
    EndReason.CRASH_LOOP: "the app can no longer be restarted",
    EndReason.INTERRUPTED: "interrupted",
    EndReason.ERROR: "stopped by an error",
}
_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 3600


def _duration(value: timedelta) -> str:
    """Whole seconds, rounded down: `42 s`, `3 min 00 s` or `1 h 02 min 05 s`."""
    seconds = value // timedelta(seconds=1)
    hours, rest = divmod(seconds, _SECONDS_PER_HOUR)
    minutes, seconds = divmod(rest, _SECONDS_PER_MINUTE)
    if hours:
        return f"{hours} h {minutes:02d} min {seconds:02d} s"
    if minutes:
        return f"{minutes} min {seconds:02d} s"
    return f"{seconds} s"


def render_run_summary(
    context: SessionContext, ended: SessionEnded, outcome: SessionOutcome
) -> str:
    """What `run` prints when the session is over, one item on each line (ADR-0057).

    `context` holds the findings and the interruptions of the crash capture, `ended` why and
    how long, and `outcome` what neither of them holds. Messages, raw reports and instants of
    the device clock are left to the saved report; every other piece of outside text is
    escaped, so that none can add a line.
    """
    target = None if context.app is None else context.app.package
    lines = [
        f"Session ended: {_END_REASONS[ended.reason]}",
        _field(
            "Time:",
            f"active {_duration(ended.active_time)}, setup {_duration(ended.setup_time)}, "
            f"total {_duration(ended.total_time)}",
        ),
        _field("Commands:", f"{outcome.executed_commands} executed"),
        _field("Findings:", _findings(context)),
        *_finding_lines(context.crashes, target),
        *_notes(ended.reason, outcome, context.gaps),
        *_coverage_notes(outcome),
        _field("Seed:", str(context.config.seed.value)),
    ]
    return "\n".join(lines)


_FAILURE_NAMES = (
    (CrashKind.JAVA, "Java"),
    (CrashKind.NATIVE, "native"),
    (CrashKind.ANR, "ANR"),
)
_LABEL_WIDTH = 12  # as in `summarize`
_DETAIL_INDENT = " " * 6
_SEVERITY_WIDTH = max(len(severity.name) for severity in Severity)
_REASON_NOTES = {
    # The data of the app is cleared only on request (R-07).
    EndReason.CRASH_LOOP: "Note: the app may no longer start: its data was not cleared",
    EndReason.INTERRUPTED: "Note: the findings are those up to the interruption",
    EndReason.ERROR: "Note: the findings are those up to the error",
}


def _field(label: str, value: str) -> str:
    return f"{label:<{_LABEL_WIDTH}}{value}"


def _occurrences(groups: Sequence[CrashGroup]) -> str:
    total = sum(len(group.occurrences) for group in groups)
    return "1 occurrence" if total == 1 else f"{total} occurrences"


def _totals(groups: Sequence[CrashGroup]) -> str:
    """How many distinct findings and occurrences there are (ADR-0020).

    Failures are split by kind and low findings counted apart. A finding is a group, which the
    lines below show with the number of its occurrences.
    """
    failures = [group for group in groups if group.signature.kind.is_failure]
    low = [group for group in groups if not group.signature.kind.is_failure]
    parts = ["No crashes or ANRs found"]
    if failures:
        by_kind = ", ".join(
            f"{count} {name}"
            for kind, name in _FAILURE_NAMES
            if (count := sum(group.signature.kind is kind for group in failures))
        )
        noun = "crash or ANR" if len(failures) == 1 else "crashes and ANRs"
        parts = [f"{len(failures)} distinct {noun} ({by_kind}; {_occurrences(failures)})"]
    if low:
        parts.append(f"{len(low)} low ({_occurrences(low)})")
    return ", ".join(parts)


def _findings(context: SessionContext) -> str:
    """The totals, or what was recorded when the grouping at the end of the session failed."""
    if context.occurrences and not context.crashes:
        return _ungrouped(context.occurrences)
    return _totals(context.crashes)


def _ungrouped(occurrences: Sequence[CrashOccurrence]) -> str:
    total = len(occurrences)
    failures = sum(occurrence.event.kind.is_failure for occurrence in occurrences)
    crashes = "1 crash" if total == 1 else f"{total} crashes"
    split = f"{plural(failures, 'failure')}, {total - failures} low"
    return f"{crashes} recorded but not grouped ({split}); see the log"


def _order(group: CrashGroup) -> tuple[int, int, datetime, str, str, int]:
    """Failures before low findings, then the worst first, then by first occurrence.

    The last two keys only break a tie, so that the text never depends on the input order.
    """
    first = group.occurrences[0].event
    failure = 0 if group.signature.kind.is_failure else 1
    return (
        failure,
        -group.severity,
        first.occurred_at,
        group.signature.digest,
        group.package.value,
        len(group.occurrences),
    )


def _finding_lines(groups: Sequence[CrashGroup], target: PackageName | None) -> list[str]:
    lines: list[str] = []
    for number, group in enumerate(sorted(groups, key=_order), start=1):
        signature = group.signature
        line = (
            f"  {number}. {group.severity.name:<{_SEVERITY_WIDTH}}  {signature.kind.value}"
            f"  {one_line(signature.error_type)}"
            f"  \u00d7{len(group.occurrences)}"
        )
        if group.package != target:
            line += f"  [{one_line(group.package.value)}]"
        lines += [line, f"{_DETAIL_INDENT}{_top_frame(group)}"]
    return lines


def _top_frame(group: CrashGroup) -> str:
    if group.signature.frames:
        return one_line(group.signature.frames[0])
    if all(o.event.source is CrashSource.SYSTEM_EVENT for o in group.occurrences):
        return "no stack (known from system records only)"
    return "no stack"


def _coverage(coverage: VectorCoverage) -> str:
    tried = (
        f"{coverage.tried} tried"
        if coverage.total is None
        else f"{coverage.tried} of {coverage.total}"
    )
    then = ", then random" if coverage.random_phase else ""
    return f"{one_line(coverage.name)} {tried}{then}"


def _coverage_notes(outcome: SessionOutcome) -> list[str]:
    """How much of the chaos ran: a finding-free summary means little if little was tried."""
    notes: list[str] = []
    if outcome.coverage:
        notes.append(f"Coverage: {'; '.join(map(_coverage, outcome.coverage))}")
    if outcome.unavailable_vectors:
        names = ", ".join(vector.value for vector in outcome.unavailable_vectors)
        notes.append(f"Not available yet: {names}")
    if outcome.disabled_vectors:
        names = ", ".join(map(one_line, outcome.disabled_vectors))
        notes.append(f"Disabled: {names} (an unsupported command; see the log)")
    if outcome.refused_intents > 0:
        services = outcome.refused_service_intents
        part = f" ({services} to services)" if services > 0 else ""
        notes.append(f"Refused intents: {outcome.refused_intents}{part}")
    return notes


def _notes(reason: EndReason, outcome: SessionOutcome, gaps: Sequence[CrashStreamGap]) -> list[str]:
    """What the reader must know to trust the findings, only when it applies."""
    notes = [_REASON_NOTES[reason]] if reason in _REASON_NOTES else []
    if reason is EndReason.ERROR and outcome.error is not None:
        notes.append(f"Note: the session failed: {one_line(outcome.error)}")
    if outcome.allowance_used_up:
        notes.append("Note: recovery used up its allowance; the run is inconclusive")
    if gaps:
        longest = max(gap.end - gap.start for gap in gaps)
        recovered = sum(gap.reconciled for gap in gaps)
        crashes = "1 crash" if recovered == 1 else f"{recovered} crashes"
        notes.append(
            f"Capture gaps: {len(gaps)} (longest {_duration(longest)}, "
            f"{crashes} recovered); crashes may be missing"
        )
    return notes
