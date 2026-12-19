# SPDX-License-Identifier: Apache-2.0
"""The check shared by the instants of the domain: timezone-aware and in UTC."""

from datetime import datetime, timedelta

from bombarda.domain.errors import InvariantViolation


def require_utc(value: datetime) -> None:
    if value.utcoffset() != timedelta():
        raise InvariantViolation(f"a time is timezone-aware and in UTC, got {value.isoformat()}")
