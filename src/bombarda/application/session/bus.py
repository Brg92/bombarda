# SPDX-License-Identifier: Apache-2.0
"""The event bus of a session, whose error log holds no secret (ADR-0050 j, ADR-0056).

The same masked traceback is what a session logs for its own unexpected errors (ADR-0058).
"""

import logging
import traceback
from collections.abc import Callable, Mapping

from bombarda.application.event_bus import DomainEventBus, SubscriberFailure
from bombarda.domain.events import DomainEvent
from bombarda.domain.secret import Placeholder, Secret, mask_secrets

_logger = logging.getLogger(__name__)

# Marks a record whose message holds a traceback, so that the command line keeps its lines.
TRACEBACK_RECORD = "bombarda_traceback"


def log_masked_traceback(
    logger: logging.Logger,
    heading: str,
    error: BaseException,
    secrets: Mapping[Placeholder, Secret],
) -> None:
    """Log `heading` and the traceback of `error`, with the values of `secrets` masked."""
    text = "".join(traceback.format_exception(type(error), error, error.__traceback__))
    logger.error(
        "%s\n%s", heading, mask_secrets(text, secrets).rstrip(), extra={TRACEBACK_RECORD: True}
    )


def masking_error_handler(
    secrets: Mapping[Placeholder, Secret],
) -> Callable[[SubscriberFailure[DomainEvent]], None]:
    """An error handler that logs the traceback of a failing subscriber with `secrets` masked.

    The message of an exception can carry a value that the app showed. The event itself is not
    logged, only its type, as the default handler does.
    """

    def handle(failure: SubscriberFailure[DomainEvent]) -> None:
        heading = f"subscriber {failure.subscriber} failed on {type(failure.event).__name__}"
        log_masked_traceback(_logger, heading, failure.error, secrets)

    return handle


def session_event_bus(secrets: Mapping[Placeholder, Secret]) -> DomainEventBus:
    """The bus of a session, which masks the secrets in the tracebacks it logs."""
    return DomainEventBus(masking_error_handler(secrets))
