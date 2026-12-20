# SPDX-License-Identifier: Apache-2.0
"""What a device says about starting, stopping and watching the process of an app (ADR-0040)."""

import re
from datetime import UTC, datetime, timedelta

from bombarda.domain.errors import CommandFailed, PortError
from bombarda.domain.identity import PackageName

# `<package>/<class>`, as `cmd package` prints a component.
_COMPONENT = re.compile(r"(?P<package>[A-Za-z0-9_.]+)/(?P<name>[A-Za-z0-9_.$]+)")
_NOT_FOUND = "No activity found"


def parse_launcher(output: str, app: PackageName) -> str | None:
    """The first activity of `app` among the lines of `cmd package ... --brief`.

    `None` when the app has no launcher activity or is not installed, and also when the answer
    is the system's chooser, which `resolve-activity` gives for several of them.
    """
    for line in output.splitlines():
        match = _COMPONENT.fullmatch(line.strip())
        if match and match["package"] == app.value:
            return match[0]
    return None


def no_launcher(output: str, app: PackageName) -> CommandFailed:
    """The error of an app that cannot be launched."""
    said = output.strip()
    reason = "" if not said or _NOT_FOUND in said else f": {said.splitlines()[-1].strip()}"
    return CommandFailed(
        f"{app.value} cannot be launched: it is not installed or has no launcher activity{reason}"
    )


def start_failure(output: str) -> str | None:
    """Why `start -W` did not start the activity, or `None` if it did.

    A start that was accepted prints `Starting:`. Whether the activity then drew, which `Status:`
    tells, is not part of the answer.
    """
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    errors = [line for line in lines if line.startswith(("Error", "java.lang.", "Exception"))]
    if errors:
        return "; ".join(errors)
    if any(line.startswith("Starting:") for line in lines):
        return None
    return lines[-1] if lines else "the start command printed nothing"


def parse_pidof(output: str) -> bool:
    """Whether `pidof` found a process. It prints their ids, or nothing."""
    ids = output.split()
    if all(pid.isascii() and pid.isdigit() for pid in ids):
        return bool(ids)
    raise PortError(f"the process of the app could not be looked up: {output.strip()}")


_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
_NANOSECONDS = re.compile(r"(?P<seconds>\d{1,12})(?:\.(?P<fraction>\d{1,9}))?")


def parse_device_epoch(output: str) -> datetime:
    """The time `date +%s.%N` printed, to the microsecond, as an aware UTC time.

    It is read as text, not as a float, so that the nanoseconds are not rounded by the type.
    """
    match = _NANOSECONDS.fullmatch(output.strip())
    if match is None:
        raise PortError(f"the clock of the device could not be read: {output.strip()[:80]!r}")
    micros = int((match["fraction"] or "0").ljust(9, "0")) // 1000
    return _EPOCH + timedelta(seconds=int(match["seconds"]), microseconds=micros)
