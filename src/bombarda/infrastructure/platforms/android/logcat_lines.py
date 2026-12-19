# SPDX-License-Identifier: Apache-2.0
"""One line of `logcat -v threadtime`, read into a value (ADR-0050 d).

The adapter asks for `-v threadtime -v epoch`, whose times are seconds since 1970 on the
device clock. The year-less default form and the `-v year -v UTC` form are read too: the first
is what the golden samples hold, the second is the fallback of ADR-0050.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone

_TAIL = r"\s+(?P<pid>\d+)\s+(?P<tid>\d+)\s+(?P<level>[VDIWEFS])\s(?P<rest>.*)$"
_EPOCH = re.compile(rf"^\s*(?P<seconds>\d+)\.(?P<millis>\d{{3}}){_TAIL}")
_YEAR = re.compile(
    r"^(?P<year>\d{4})-(?P<month>\d\d)-(?P<day>\d\d) (?P<clock>\d\d:\d\d:\d\d)\.(?P<millis>\d{3})"
    rf" (?P<zone>[+-]\d{{4}}){_TAIL}"
)
_DEFAULT = re.compile(
    rf"^(?P<month>\d\d)-(?P<day>\d\d) (?P<clock>\d\d:\d\d:\d\d)\.(?P<millis>\d{{3}}){_TAIL}"
)
_TAG = re.compile(r"^(?P<tag>.*?)\s*:(?: (?P<message>.*))?$")


@dataclass(frozen=True)
class LogLine:
    """A log entry. `time` is aware, in UTC, and read from the clock of the device."""

    time: datetime
    pid: int
    tid: int
    level: str
    tag: str
    message: str


@dataclass(frozen=True)
class TimeReference:
    """What a line with no year needs: the year, and the zone of the device."""

    year: int
    offset: timedelta


def parse_log_line(text: str, reference: TimeReference | None = None) -> LogLine | None:
    """Read one line, or return `None` for a header, an empty line or anything else."""
    time: datetime | None
    if match := _EPOCH.match(text):
        time = datetime.fromtimestamp(int(match["seconds"]), UTC) + timedelta(
            milliseconds=int(match["millis"])
        )
    elif match := _YEAR.match(text):
        time = _local_time(int(match["year"]), match, timezone(_zone_offset(match["zone"])))
    elif (match := _DEFAULT.match(text)) and reference is not None:
        time = _local_time(reference.year, match, timezone(reference.offset))
    else:
        return None
    tagged = _TAG.match(match["rest"])
    if time is None or tagged is None:
        return None
    return LogLine(
        time=time,
        pid=int(match["pid"]),
        tid=int(match["tid"]),
        level=match["level"],
        tag=tagged["tag"],
        message=tagged["message"] or "",
    )


def _local_time(year: int, match: re.Match[str], zone: timezone) -> datetime | None:
    hour, minute, second = (int(part) for part in match["clock"].split(":"))
    try:
        local = datetime(
            year,
            int(match["month"]),
            int(match["day"]),
            hour,
            minute,
            second,
            int(match["millis"]) * 1000,
            tzinfo=zone,
        )
    except ValueError:
        return None
    return local.astimezone(UTC)


def _zone_offset(zone: str) -> timedelta:
    sign = -1 if zone[0] == "-" else 1
    return sign * timedelta(hours=int(zone[1:3]), minutes=int(zone[3:5]))
