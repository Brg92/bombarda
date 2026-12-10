# SPDX-License-Identifier: Apache-2.0
"""The check shared by the duration fields of the domain (ADR-0030)."""

from datetime import timedelta

from bombarda.domain.errors import InvariantViolation


def require_not_negative(duration: timedelta) -> None:
    if duration < timedelta():
        raise InvariantViolation(f"a duration cannot be negative, got {duration}")
